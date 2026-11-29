-- Stage 1 (InvoiceIQ): add vendor_tax_id, customer_name, and discount to invoices,
-- expose them on v_invoice_detail, and allow confirming/correcting new header fields
-- (vendor_tax_id, customer_name, discount, bank_iban, bank_routing, bank_account) in rpc_confirm_fields.

alter table public.invoices
  add column if not exists vendor_tax_id text,
  add column if not exists customer_name text,
  add column if not exists discount numeric(12,2) not null default 0;

create or replace view public.v_invoice_detail with (security_invoker = true) as
select i.org_id, i.id as invoice_id, i.document_id,
       i.invoice_number, i.terms, i.currency::text as currency, i.invoice_date, i.due_date,
       i.subtotal, i.tax, i.freight, i.total, i.status, i.doc_confidence, i.gate_passed, i.touchless,
       i.human_touches, i.extraction_mode, i.received_at, i.posted_at, i.duplicate_of,
       i.vendor_id, v.display_name as vendor_name, v.legal_name as vendor_legal_name, v.category as vendor_category,
       en.id as entity_id, en.name as entity_name, en.short_code as entity_short_code,
       l.id as location_id, l.name as location_name, l.code as location_code,
       po.id as po_id, po.po_number, po.total as po_total, po.source as po_source,
       grn.grn_numbers, grn.grn_received_at, gf.grn_in_full,
       doc.channel, doc.storage_path, doc.original_filename, doc.mime, doc.page_count, doc.preprocessing, doc.source_meta,
       run.id as run_id, run.run_number, run.workflow_version,
       coalesce(flds.fields, '{}'::jsonb) as fields,
       coalesce(lns.lines, '[]'::jsonb)   as lines,
       ep.system as erp_system, ep.external_id as erp_external_id, ep.status as erp_status,
       i.vendor_tax_id, i.customer_name, i.discount
from public.invoices i
join public.documents doc on doc.id = i.document_id
left join public.vendors v on v.id = i.vendor_id
left join public.locations l on l.id = i.location_id
left join public.entities en on en.id = coalesce(i.entity_id, l.entity_id)
left join public.purchase_orders po on po.id = i.po_id
left join lateral (
  select array_agg(g.grn_number order by g.received_at) as grn_numbers, max(g.received_at) as grn_received_at
  from public.goods_receipts g where g.po_id = po.id) grn on true
left join lateral (
  select case when po.id is null then null
              else coalesce(bool_and(coalesce(rcv.q, 0) >= pl.qty), false) end as grn_in_full
  from public.po_lines pl
  left join lateral (select sum(gl.qty_received) as q from public.grn_lines gl where gl.po_line_id = pl.id) rcv on true
  where pl.po_id = po.id) gf on true
left join lateral (
  select r.id, r.run_number, r.workflow_version from public.pipeline_runs r
  where r.invoice_id = i.id order by r.started_at desc limit 1) run on true
left join lateral (
  select jsonb_object_agg(f.field, jsonb_build_object(
           'value', f.value, 'confidence', f.confidence, 'raw_confidence', f.raw_confidence, 'bbox', f.bbox,
           'source', f.source, 'version', f.version, 'set_by', f.set_by, 'set_at', f.set_at)) as fields
  from (select distinct on (x.field) x.* from public.invoice_fields x
        where x.invoice_id = i.id order by x.field, x.version desc) f) flds on true
left join lateral (
  select jsonb_agg(jsonb_build_object(
           'id', il.id, 'line_no', il.line_no, 'description', il.description, 'qty', il.qty, 'uom', il.uom,
           'unit_price', il.unit_price, 'amount', il.amount, 'confidences', il.confidences, 'bboxes', il.bboxes,
           'gl_number', ga.number, 'gl_name', ga.name, 'gl_confidence', il.gl_confidence,
           'po_line_id', il.po_line_id, 'item_id', il.item_id) order by il.line_no) as lines
  from public.invoice_lines il left join public.gl_accounts ga on ga.id = il.gl_account_id
  where il.invoice_id = i.id) lns on true
left join lateral (
  select p.system, p.external_id, p.status from public.erp_postings p
  where p.invoice_id = i.id order by (p.status = 'posted') desc, p.posted_at desc nulls last limit 1) ep on true;

create or replace function public.rpc_confirm_fields(p_invoice_id uuid, p_fields jsonb, p_time_spent int default null)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
  v_uid uuid := auth.uid();
  v_actor_type public.actor_type := public.ledgic_actor_type();
  v_exc public.exceptions%rowtype;
  v_inv public.invoices%rowtype;
  v_role public.member_role;
  v_item jsonb;
  v_field text;
  v_key text;
  v_val text;
  v_num numeric;
  v_date date;
  v_prev public.invoice_fields%rowtype;
  v_line public.invoice_lines%rowtype;
  v_old text;
  v_old_conf numeric;
  v_is_changed boolean;
  v_monetary boolean;
  v_changed int := 0;
  v_new_id uuid;
  v_version int;
  v_approval uuid;
  v_run uuid;
  v_name text;
  v_spent int;
begin
  if v_uid is null then
    perform public.ledgic_error('FORBIDDEN', 'Not signed in');
  end if;

  select * into v_inv from public.invoices where id = p_invoice_id;
  if not found or not public.is_member(v_inv.org_id) then
    perform public.ledgic_error('NOT_FOUND', 'Invoice not found');
  end if;

  v_role := public.member_role_of(v_inv.org_id);
  if public.role_rank(v_role) < 1 then
    perform public.ledgic_error('FORBIDDEN', 'Read-only access');
  end if;

  -- Lock order everywhere: exception, then invoice.
  select * into v_exc from public.exceptions
   where invoice_id = p_invoice_id and type = 'extraction_review' and status <> 'resolved'
   order by opened_at limit 1 for update;
  if not found then
    perform public.ledgic_error('CONFLICT', 'No open extraction review for this invoice');
  end if;
  select * into v_inv from public.invoices where id = p_invoice_id for update;

  if p_fields is null or jsonb_typeof(p_fields) <> 'array' then
    perform public.ledgic_error('INVALID', 'Fields must be a list');
  end if;

  for v_item in select value from jsonb_array_elements(p_fields) loop
    v_val := nullif(btrim(v_item ->> 'value'), '');

    if v_item ? 'line_id' then
      -------------------------------------------------------------------- line cell
      v_key := v_item ->> 'key';
      select * into v_line from public.invoice_lines
       where id = public.try_uuid(v_item ->> 'line_id') and invoice_id = p_invoice_id for update;
      if not found then
        perform public.ledgic_error('INVALID', 'Unknown invoice line');
      end if;
      if v_key is null or v_key not in ('qty', 'unit_price', 'amount', 'description', 'uom') then
        perform public.ledgic_error('INVALID', 'Unknown line field');
      end if;
      if v_val is null then
        perform public.ledgic_error('INVALID', format('A value is required for %s', v_key));
      end if;
      v_old_conf := case when jsonb_typeof(v_line.confidences -> v_key) = 'number'
                         then (v_line.confidences ->> v_key)::numeric end;

      if v_key in ('qty', 'unit_price', 'amount') then
        v_num := public.ledgic_parse_amount(v_val, replace(v_key, '_', ' '));
        v_old := case v_key when 'qty' then v_line.qty::text when 'unit_price' then v_line.unit_price::text
                            else v_line.amount::text end;
        v_is_changed := (case v_key when 'qty' then v_line.qty when 'unit_price' then v_line.unit_price
                                    else v_line.amount end) is distinct from v_num;
        v_val := v_num::text;
      else
        v_old := case v_key when 'description' then v_line.description else v_line.uom end;
        v_is_changed := v_old is distinct from v_val;
      end if;

      update public.invoice_lines
         set qty         = case when v_key = 'qty' then v_num else qty end,
             unit_price  = case when v_key = 'unit_price' then v_num else unit_price end,
             amount      = case when v_key = 'amount' then v_num else amount end,
             description = case when v_key = 'description' then v_val else description end,
             uom         = case when v_key = 'uom' then v_val else uom end,
             confidences = jsonb_set(coalesce(confidences, '{}'::jsonb), array[v_key], to_jsonb(1.0))
       where id = v_line.id;

      v_monetary := v_is_changed and v_key in ('qty', 'unit_price', 'amount');
      perform public.audit_write(v_inv.org_id, v_actor_type, v_uid::text,
        case when v_is_changed then 'field.corrected' else 'field.confirmed' end,
        'invoice_line', v_line.id::text,
        jsonb_build_object('field', v_key, 'line_no', v_line.line_no, 'value', v_old, 'confidence', v_old_conf),
        jsonb_build_object('field', v_key, 'line_no', v_line.line_no, 'value', v_val, 'confidence', 1.0,
                           'invoice_id', p_invoice_id, 'monetary', v_monetary));

    elsif v_item ? 'field' then
      -------------------------------------------------------------------- header field
      v_field := v_item ->> 'field';
      if v_field is null or v_field not in (
          'vendor_name', 'vendor_tax_id', 'customer_name',
          'invoice_number', 'invoice_date', 'due_date', 'terms',
          'po_reference', 'subtotal', 'discount', 'tax', 'freight', 'total', 'currency',
          'remit_to_name', 'remit_to_address', 'remit_to',
          'bank_routing', 'bank_account', 'bank_iban', 'bank_details') then
        perform public.ledgic_error('INVALID', 'Unknown field');
      end if;
      if v_field in ('subtotal', 'total') then
        v_num := public.ledgic_parse_amount(v_val, v_field);
        v_val := v_num::text;
      elsif v_field in ('discount', 'tax', 'freight') then
        v_num := public.ledgic_parse_amount(coalesce(v_val, '0'), v_field, true);
        v_val := v_num::text;
      elsif v_field in ('invoice_date', 'due_date') then
        if v_val is null then
          perform public.ledgic_error('INVALID', format('A value is required for %s', replace(v_field, '_', ' ')));
        end if;
        v_date := public.ledgic_parse_date(v_val, replace(v_field, '_', ' '));
        v_val := v_date::text;
      elsif v_field in ('invoice_number', 'vendor_name') and v_val is null then
        perform public.ledgic_error('INVALID', format('A value is required for %s', replace(v_field, '_', ' ')));
      end if;

      select * into v_prev from public.invoice_fields
       where invoice_id = p_invoice_id and field = v_field order by version desc limit 1;
      v_version := coalesce(v_prev.version, 0) + 1;
      v_old := v_prev.value;
      if v_field in ('subtotal', 'discount', 'total', 'tax', 'freight') then
        v_is_changed := public.ledgic_try_numeric(v_old) is distinct from v_num;
      else
        v_is_changed := v_old is distinct from v_val;
      end if;

      insert into public.invoice_fields (invoice_id, field, value, confidence, raw_confidence, bbox, source, version, set_by)
      values (p_invoice_id, v_field, v_val, 1.000, v_prev.raw_confidence, v_prev.bbox, 'human', v_version, v_uid)
      returning id into v_new_id;

      update public.invoices
         set invoice_number = case when v_field = 'invoice_number' then v_val else invoice_number end,
             invoice_date   = case when v_field = 'invoice_date' then v_date else invoice_date end,
             due_date       = case when v_field = 'due_date' then v_date else due_date end,
             terms          = case when v_field = 'terms' then v_val else terms end,
             vendor_tax_id  = case when v_field = 'vendor_tax_id' then v_val else vendor_tax_id end,
             customer_name  = case when v_field = 'customer_name' then v_val else customer_name end,
             subtotal       = case when v_field = 'subtotal' then v_num else subtotal end,
             discount       = case when v_field = 'discount' then v_num else discount end,
             tax            = case when v_field = 'tax' then v_num else tax end,
             freight        = case when v_field = 'freight' then v_num else freight end,
             total          = case when v_field = 'total' then v_num else total end
       where id = p_invoice_id;

      v_monetary := v_is_changed and v_field in ('total', 'subtotal', 'discount', 'tax', 'freight');
      perform public.audit_write(v_inv.org_id, v_actor_type, v_uid::text,
        case when v_is_changed then 'field.corrected' else 'field.confirmed' end,
        'invoice_field', v_new_id::text,
        jsonb_build_object('field', v_field, 'value', v_old, 'confidence', v_prev.confidence, 'version', v_prev.version),
        jsonb_build_object('field', v_field, 'value', v_val, 'confidence', 1.0, 'version', v_version,
                           'invoice_id', p_invoice_id, 'monetary', v_monetary));
    else
      perform public.ledgic_error('INVALID', 'Each item needs "field" or "line_id"');
    end if;

    if v_is_changed then
      v_changed := v_changed + 1;
    end if;
  end loop;

  update public.invoices
     set gate_passed = true, human_touches = human_touches + 1, touchless = false, status = 'extracted'
   where id = p_invoice_id;

  v_spent := least(greatest(coalesce(p_time_spent,
               extract(epoch from now() - v_exc.first_viewed_at)::int), 0), 1800);

  update public.exceptions set status = 'resolved', resolved_at = now() where id = v_exc.id;

  insert into public.approvals (org_id, exception_id, actor_id, action, comment, time_spent_seconds)
  values (v_exc.org_id, v_exc.id, v_uid, 'confirm_fields', null, v_spent)
  returning id into v_approval;

  perform public.audit_write(v_exc.org_id, v_actor_type, v_uid::text, 'decision.confirm_fields', 'approval',
    v_approval::text, null,
    jsonb_build_object('exception_id', v_exc.id, 'invoice_id', p_invoice_id, 'action', 'confirm_fields',
                       'changed', v_changed, 'time_spent_seconds', v_spent));
  perform public.audit_write(v_exc.org_id, v_actor_type, v_uid::text, 'exception.resolved', 'exception',
    v_exc.id::text, jsonb_build_object('status', v_exc.status),
    jsonb_build_object('status', 'resolved', 'invoice_id', p_invoice_id, 'approval_id', v_approval));

  select full_name into v_name from public.profiles where user_id = v_uid;
  v_run := public.ledgic_resume_run(v_exc, 'enrichment',
    jsonb_build_object('action', 'confirm_fields', 'approval_id', v_approval, 'actor_id', v_uid,
                       'changed', v_changed, 'pay_amount', null, 'hold_amount', null, 'extra', '{}'::jsonb),
    'review', 'Confirmed by ' || coalesce(v_name, 'a reviewer'), true, v_uid);

  return jsonb_build_object('approval_id', v_approval, 'run_id', v_run, 'changed', v_changed);
end $$;

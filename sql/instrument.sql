-- Source: https://datacenter.plkhealth.go.th/instrument/instrument.sql
-- Wang Thong: nhso_adp_code supplies the provincial billcode.
select (select hospitalcode from opdconfig limit 1) as hospcode,
  x.fy as fiscal_year,
  ifnull(x.billcode, 'ALL') as billcode,
  ifnull(x.fund, 'ALL') as fund,
  x.person_count, x.visit_count, x.qty, x.amount
from (
  select b.fy, b.billcode, b.fund,
    count(distinct b.hn) as person_count, count(distinct b.visit) as visit_count,
    sum(b.qty) as qty, round(sum(b.sum_price), 2) as amount
  from (
    select year(o.rxdate) + if(month(o.rxdate) >= 10, 544, 543) as fy,
      o.hn, o.qty, o.sum_price, n.nhso_adp_code as billcode,
      if(ifnull(o.an, '') = '', concat('V', o.vn), concat('A', o.an)) as visit,
      case when o.pttype = '74' and n.nhso_adp_code in ('8706', '8707', '8709', '8710', '8711', '8901', '8902') then 'DIS'
        when p.hipdata_code in ('UCS', 'WEL') then 'UCS'
        when p.hipdata_code in ('OFC', 'LGO', 'SSS') then p.hipdata_code else 'OTHER' end as fund
    from opitemrece o
    join nondrugitems n on n.icode = o.icode
    left join pttype p on p.pttype = o.pttype
    where o.rxdate between '2025-10-01' and curdate()
      and n.nhso_adp_code in ('8307', '8607', '8608', '8701', '8703', '8704', '8705', '8706', '8707', '8708', '8709', '8710', '8711', '8901', '8902')
  ) b
  group by b.fy, b.billcode, b.fund with rollup
  union all
  select b.fy, 'ALL', b.fund,
    count(distinct b.hn), count(distinct b.visit), sum(b.qty), round(sum(b.sum_price), 2)
  from (
    select year(o.rxdate) + if(month(o.rxdate) >= 10, 544, 543) as fy,
      o.hn, o.qty, o.sum_price,
      if(ifnull(o.an, '') = '', concat('V', o.vn), concat('A', o.an)) as visit,
      case when o.pttype = '74' and n.nhso_adp_code in ('8706', '8707', '8709', '8710', '8711', '8901', '8902') then 'DIS'
        when p.hipdata_code in ('UCS', 'WEL') then 'UCS'
        when p.hipdata_code in ('OFC', 'LGO', 'SSS') then p.hipdata_code else 'OTHER' end as fund
    from opitemrece o
    join nondrugitems n on n.icode = o.icode
    left join pttype p on p.pttype = o.pttype
    where o.rxdate between '2025-10-01' and curdate()
      and n.nhso_adp_code in ('8307', '8607', '8608', '8701', '8703', '8704', '8705', '8706', '8707', '8708', '8709', '8710', '8711', '8901', '8902')
  ) b
  group by b.fy, b.fund
) x
where x.fy is not null
order by x.fy, if(ifnull(x.billcode, 'ALL') = 'ALL', 1, 0), x.billcode, if(ifnull(x.fund, 'ALL') = 'ALL', 1, 0), x.fund

-- From ldbc/ldbc_snb_interactive_v1_impls postgres/queries/interactive-complex-7.sql (Apache-2.0), adapted.
select p_personid, p_firstname, p_lastname, l.l_creationdate, m_messageid,
    COALESCE(m_ps_imagefile, m_content),
    timestampdiff(minute, m_creationdate, l.l_creationdate) as minutesLatency,
    (case when exists (select 1 from knows where k_person1id = {personId} and k_person2id = p_personid) then 0 else 1 end) as isnew
from
  (select l_personid, max(l_creationdate) as l_creationdate
   from likes, message
   where
     m_messageid = l_messageid and
     m_creatorid = {personId}
   group by l_personid
   order by l_creationdate desc, l_personid asc
   limit 20
  ) tmp, message, person, likes as l
where
    p_personid = tmp.l_personid and
    tmp.l_personid = l.l_personid and
    tmp.l_creationdate = l.l_creationdate and
    l.l_messageid = m_messageid
order by l.l_creationdate desc, p_personid asc, m_messageid asc


-- From ldbc/ldbc_snb_interactive_v1_impls postgres/queries/interactive-short-2.sql (Apache-2.0), adapted.
with recursive cposts(m_messageid, m_content, m_ps_imagefile, m_creationdate, m_c_replyof, m_creatorid) AS (
      select m_messageid, m_content, m_ps_imagefile, m_creationdate, m_c_replyof, m_creatorid
      from message
      where m_creatorid = {personId}
      order by m_creationdate desc, m_messageid desc
      limit 10
), parent(postid,replyof,orig_postid,creator) AS (
      select m_messageid, m_c_replyof, m_messageid, m_creatorid from cposts
    UNION ALL
      select m_messageid, m_c_replyof, orig_postid, m_creatorid
      from message,parent
      where m_messageid=replyof
)
select p1.m_messageid, COALESCE(m_ps_imagefile, m_content, ''), p1.m_creationdate,
       p2.m_messageid as rootid, p2.p_personid, p2.p_firstname, p2.p_lastname
from 
     (select m_messageid, m_content, m_ps_imagefile, m_creationdate, m_c_replyof from cposts
     ) p1
left join
     (select orig_postid, postid as m_messageid, p_personid, p_firstname, p_lastname
      from parent, person
      where replyof is null and creator = p_personid
     )p2  
on p2.orig_postid = p1.m_messageid
order by p1.m_creationdate desc, p1.m_messageid desc

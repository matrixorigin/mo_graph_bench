-- From ldbc/ldbc_snb_interactive_v1_impls postgres/queries/interactive-short-5.sql (Apache-2.0), adapted.
select p_personid, p_firstname, p_lastname
from message, person
where m_messageid = {messageId} and m_creatorid = p_personid

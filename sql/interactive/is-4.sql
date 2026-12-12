-- From ldbc/ldbc_snb_interactive_v1_impls postgres/queries/interactive-short-4.sql (Apache-2.0), adapted.
select COALESCE(m_ps_imagefile, m_content, ''), m_creationdate
from message
where m_messageid = {messageId}

-- From ldbc/ldbc_snb_interactive_v1_impls postgres/queries/interactive-short-1.sql (Apache-2.0), adapted.
select p_firstname, p_lastname, p_birthday, p_locationip, p_browserused, p_placeid, p_gender,  p_creationdate
from person
where p_personid = {personId}

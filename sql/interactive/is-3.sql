-- From ldbc/ldbc_snb_interactive_v1_impls postgres/queries/interactive-short-3.sql (Apache-2.0), adapted.
select p_personid, p_firstname, p_lastname, k_creationdate
from knows, person
where k_person1id = {personId} and k_person2id = p_personid
order by k_creationdate desc, p_personid asc

-- Walks of exactly 3 hop(s) from one person, every hop a join.
select count(*), count(distinct k3.k_person2id)
from knows k1 join knows k2 on k2.k_person1id = k1.k_person2id join knows k3 on k3.k_person1id = k2.k_person2id
where k1.k_person1id = {personId}

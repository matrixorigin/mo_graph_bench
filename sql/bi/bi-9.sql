-- From ldbc/ldbc_snb_bi umbra/queries/bi-9.sql (Apache-2.0), adapted.
WITH
MPP AS (SELECT RootPostId, count(*) as MessageCount FROM Message WHERE Message.creationDate BETWEEN {startDate} AND {endDate} GROUP BY RootPostId)
SELECT Person.id AS person_id
     , Person.firstName AS person_firstName
     , Person.lastName AS person_lastName
     , count(Post.id) AS threadCount
     , sum(MPP.MessageCount) AS messageCount
  FROM Person
  JOIN Post_View Post
    ON Person.id = Post.CreatorPersonId
  JOIN MPP
    ON Post.id = MPP.RootPostId
 WHERE Post.creationDate BETWEEN {startDate} AND {endDate}
 GROUP BY Person.id, Person.firstName, Person.lastName
 ORDER BY messageCount DESC, Person.id
 LIMIT 100


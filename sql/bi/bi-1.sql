-- From ldbc/ldbc_snb_bi umbra/queries/bi-1.sql (Apache-2.0), adapted.
WITH
  message_count AS (
    SELECT count(*) AS cnt
      FROM Message
     WHERE creationDate < {datetime}
)
, message_prep AS (
    SELECT extract(year from creationDate) AS messageYear
         , ParentMessageId IS NOT NULL AS isComment
         , CASE
             WHEN length <  40 THEN 0 -- short
             WHEN length <  80 THEN 1 -- one liner
             WHEN length < 160 THEN 2 -- tweet
             ELSE                   3 -- long
           END AS lengthCategory
         , length
      FROM Message
     WHERE creationDate < {datetime}
       AND content IS NOT NULL
)
SELECT messageYear, isComment, lengthCategory
     , count(*) AS messageCount
     , avg(cast(length AS double)) AS averageMessageLength
     , sum(length) AS sumMessageLength
     , cast(count(*) AS double) / mc.cnt AS percentageOfMessages
  FROM message_prep
     , message_count mc
 GROUP BY messageYear, isComment, lengthCategory, mc.cnt
 ORDER BY messageYear DESC, isComment ASC, lengthCategory ASC


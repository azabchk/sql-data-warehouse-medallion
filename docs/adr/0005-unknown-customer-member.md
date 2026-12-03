# ADR 0005: Missing Customer ID maps to Unknown/Guest member (-1)

Status: accepted (real-data mode). 229,600 of 1,067,371 real lines
have no Customer ID. Quarantining them would lose £2,568,806.36 net
revenue and break reconciliation to source; dropping the FK would
break the star schema. An explicit Unknown/Guest dimension member
(key -1) keeps revenue, keeps referential integrity, and makes the
unknown share measurable. Customer-level analysis must exclude -1.

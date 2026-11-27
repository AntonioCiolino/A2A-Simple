
## (d) event.orchestrator.step during a request (PLANNER=stub)

$ ask: what is the price of bread -> {"message_id":"516ca8851b2b47b1a7ba15c0d7e98b25","done":true,"body":"{\"state\": \"completed\", \"text\": \"bread costs $2.50\"}"}

event.orchestrator.step messages on the bus for message 516ca8851b2b47b1a7ba15c0d7e98b25 (events row id, node, phase):
```
2 receive start
3 receive finish
4 plan start
5 plan finish
6 match start
7 match finish
8 create_agent start
10 create_agent finish
12 receive start
13 receive finish
14 plan start
15 plan finish
16 match start
17 match finish
18 dispatch start
20 dispatch finish
21 receive start
22 receive finish
23 deliver start
24 deliver finish
25 result start
27 result finish
```

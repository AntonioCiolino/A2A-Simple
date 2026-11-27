
## (b) External agent: down, queue, drain (PLANNER=stub)

external funds agent started on :9300 (pid 46780)

$ POST /agents/external
{"agent_id":"ext-funds-37dad4","url":"http://127.0.0.1:9300","kind":"external","status":"up"}

```
$ ask: add 100 to alice
{"message_id":"38e179098f5a4a73863370b142ae4921","done":true,"body":"{\"state\": \"completed\", \"text\": \"alice balance is 100.00\"}"}
```
alice balance: 100.0

Killing the external agent (kill -9).
health check marked it:
```
agent ext-funds-37dad4       kind=external status=down  queued=0 skills=['funds']
```
sent 4 messages while it is down; agents:
```
agent ext-funds-37dad4       kind=external status=down  queued=4 skills=['funds']
```
dead letters: 0 (expected 0)

Restarting the external agent.
results delivered: 4/4
agents after restart (health check marked it up again):
```
agent ext-funds-37dad4       kind=external status=up    queued=0 skills=['funds']
```
expected alice = 100 + 4*10 = 140 (each message applied once):
alice balance: 140.0
dead letters after drain: 0 (expected 0)

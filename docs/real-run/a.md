
## (a) App, graph UI, /topology (PLANNER=stub)

```
GET / -> HTTP 200, 2869 bytes
GET /static/graph.js -> HTTP 200, 8042 bytes
GET /static/d3.v7.min.js -> HTTP 200, 279706 bytes
```

index.html script tags (d3 is served locally, no CDN):
```
<script src="/static/d3.v7.min.js"></script>
<script src="/static/graph.js"></script>
<script>
```

/topology before any agent (core nodes only):
```
{"nodes":[{"id":"ui","type":"ui","kind":"core","status":"up","queued":0},{"id":"bus","type":"bus","kind":"core","status":"up","queued":0},{"id":"orchestrator","type":"orchestrator","kind":"core","status":"up","queued":0},{"id":"factory","type":"factory","kind":"core","status":"up","queued":0}],"links":[{"source":"ui","target":"bus"},{"source":"bus","target":"orchestrator"},{"source":"bus","target":"factory"}]}
```

```
$ ask: price of milk
{"message_id":"c75590ce0afb43fe9d6621e64d5e1cc3","done":true,"body":"{\"state\": \"completed\", \"text\": \"milk costs $1.20\"}"}
```
/topology after the factory created an agent from that message:
```
{
    "nodes": [
        {
            "id": "ui",
            "type": "ui",
            "kind": "core",
            "status": "up",
            "queued": 0
        },
        {
            "id": "bus",
            "type": "bus",
            "kind": "core",
            "status": "up",
            "queued": 0
        },
        {
            "id": "orchestrator",
            "type": "orchestrator",
            "kind": "core",
            "status": "up",
            "queued": 0
        },
        {
            "id": "factory",
            "type": "factory",
            "kind": "core",
            "status": "up",
            "queued": 0
        },
        {
            "id": "grocery_price-077ae5",
            "type": "agent",
            "kind": "managed",
            "status": "up",
            "queued": 0
        }
    ],
    "links": [
        {
            "source": "ui",
            "target": "bus"
        },
        {
            "source": "bus",
            "target": "orchestrator"
        },
        {
            "source": "bus",
            "target": "factory"
        },
        {
            "source": "bus",
            "target": "grocery_price-077ae5"
        },
        {
            "source": "factory",
            "target": "grocery_price-077ae5"
        }
    ]
}
```

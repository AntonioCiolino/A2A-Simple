"""Substring -> agent type table for StubPlanner. Test data only: the app never matches keywords."""
RULES = {
    "grocery": "grocery_price", "price": "grocery_price", "milk": "grocery_price", "bread": "grocery_price",
    "eggs": "grocery_price", "apple": "grocery_price", "cost": "grocery_price",
    "route": "route_call", "call": "route_call", "phone": "route_call", "dial": "route_call", "transfer": "route_call",
    "funds": "funds", "add": "funds", "remove": "funds", "deposit": "funds", "withdraw": "funds", "balance": "funds", "account": "funds",
    "boom": "boom", "error": "boom", "fail": "boom", "throw": "boom", "retry": "boom", "flaky": "boom",
    "queue": "queue_handler", "enqueue": "queue_handler", "drain": "queue_handler", "dequeue": "queue_handler", "hold": "queue_handler",
    "nobody": "queue_handler",  # a type no test agent serves: the router asks the factory, nothing answers, no_route
}
def stub():
    from src.orchestrator.planner import StubPlanner
    return StubPlanner(RULES)

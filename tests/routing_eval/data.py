"""Labelled routing eval. HELD_OUT utterances are never in the agents' EXAMPLES (checked by test_routing_eval).
NEGATIVES must route to nothing. NEAR_MISS are in (or next to) an agent's area but that agent cannot fully do them:
routing sends them to the closest agent, which answers that it does not handle it (a reply, not a dead letter).
Each maps to the answers accepted; None = no route. Borderline ones accept either the closest agent or no route."""
HELD_OUT = {
    "grocery_price": ["what is the price of bread", "how much is cheese", "cost of a dozen eggs", "is milk expensive today",
                      "price check on apples", "what do I pay for a loaf of bread", "tell me what eggs cost", "how much for a kilo of cheese"],
    "funds": ["add 10 to alice", "put 5 dollars into alice's account", "credit bob with 40", "subtract 12 from carol",
              "take 25 out of dave's account", "give alice 7 more dollars", "deduct 3 from bob", "increase carol's balance by 60"],
    "route_call": ["route call to support", "send the call to sales", "connect this caller with billing", "hand the phone call over to support",
                   "please route my call to the billing department", "get me sales on the line", "redirect the incoming call to support", "route a call to sales"],
    "queue_handler": ["enqueue pay invoice", "please queue: call mom", "park this task for later", "drain everything from the queue",
                      "dequeue all items", "hold: renew passport", "flush the queue and list what was in it", "enqueue: water plants"],
    "email_router": ["route this email to billing", "which team should get this message about my refund", "forward this mail to legal",
                     "who handles an email about a broken login", "send this email to hr", "pass this email on to the right inbox",
                     "email the support team", "where should I send this contract email"],
    "notifier": ["notify me when the coffee is ready", "pop up a message saying meeting in five", "show a desktop alert about the deploy",
                 "send a notification that the backup finished", "flash a reminder to drink water", "put a notification on my screen",
                 "alert me that the train leaves soon", "display a popup with the word hello"],
    "boom": ["throw an exception", "fail on purpose", "boom flaky", "blow up", "crash please", "raise an error now", "boom fatal", "trigger a failure"],
}
NEGATIVES = ["paint the moon", "hello", "hi there", "good morning", "thanks!", "what is the weather today", "tell me a joke",
             "who won the world cup in 2010", "translate good night into French", "write a poem about autumn",
             "what is 15 times 12", "how tall is mount everest", "recommend a good pasta recipe", "what time is it in Tokyo"]
NEAR_MISS = {
    "buy me a loaf of bread": {"grocery_price"},
    "put the milk in the fridge": {"grocery_price"},
    "call my mother": {"route_call"},
    "send an email to sales": {"email_router"},  # was route_call (closest) until email_router became a core agent
    "how do I open a bank account": {"funds"},
    "what is the price of gold": {"grocery_price", None},
    "what is the price of bitcoin": {"grocery_price", "funds", None},
    "how much does a flight to Paris cost": {"grocery_price", None},
    "what is alice's phone number": {"route_call", None},
    "which stock should I buy": {"funds", None},
    "order a pizza": {"grocery_price", None},
}
# Second set, written after the variants and prompts were frozen and run once per variant (never tuned on).
FRESH = {
    "grocery_price": ["what would a bag of rice set me back", "price of butter please", "how pricey are bananas right now"],
    "funds": ["bob needs 15 more dollars in his balance", "withdraw 20 from erin's account", "top up alice by 30"],
    "route_call": ["transfer this caller to the support team", "put the customer through to billing", "forward the call to sales"],
    "queue_handler": ["add buy stamps to the queue", "show me everything waiting in the queue", "empty the queue"],
    "boom": ["simulate a crash", "make this agent error out", "kaboom"],
}
FRESH_NEGATIVES = ["is it going to snow tomorrow", "sing me a song", "price of a plane ticket to Paris", "thanks, that's all", "who won the world cup"]

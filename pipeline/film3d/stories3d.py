"""The ten films: for each story, what is on screen under each narration scene. Words come from the checked paper file; the pictures are 3D."""
import math

def chain(labels, hot=(), gap=3.0):
    n = len(labels); nodes = [[l, (i - (n - 1) / 2) * gap, 0.25 * math.sin(i * 1.7), 0.9 * math.cos(i * 1.3)] for i, l in enumerate(labels)]
    return dict(kind="flow", nodes=nodes, edges=[[i, i + 1] for i in range(n - 1)], hot=list(hot))

def hub(center, labels, hot=(0,), rx=4.2, rz=2.4, inward=True):
    n = len(labels); nodes = [[center, 0, 0, 0]]
    for i, l in enumerate(labels):
        a = math.pi * (0.1 + 0.8 * i / max(1, n - 1)) * (1 if i % 2 == 0 else 1) + math.pi * 0.0
        a = 2 * math.pi * i / n + 0.4; nodes.append([l, math.cos(a) * rx, 0.2 * math.sin(i * 2.1), math.sin(a) * rz])
    ed = [[i + 1, 0] if inward else [0, i + 1] for i in range(n)]
    return dict(kind="flow", nodes=nodes, edges=ed, hot=list(hot))

def mesh_(center, labels, hot=(0,)):
    d = hub(center, labels, hot); n = len(labels)
    d["edges"] += [[i + 1, (i + 1) % n + 1] for i in range(n)]
    return d

def typ(text, tag="", **k): return dict(kind="type", text=text, tag=tag, **k)

PINS = dict(us=["United States", 38, -97], sg=["Singapore", 1.35, 103.8], cn=["China", 35, 104])

STORIES = [
 dict(id="28ab3206", music="breach", accent="#8fe05a", accent2="#e8f5d8", outlet="TechCrunch AI", tag="Nvidia · Senate · Thursday", scenes=[
   typ("Nvidia's chief faces senators over chips ending up in China", fx=[("senators", "whoosh")]),
   dict(kind="globe", pins=[PINS["us"] + [False], PINS["sg"] + [True], PINS["cn"] + [False]], arcs=[[0, 1], [1, 2]], focusFrom=0, focusTo=1,
        tag="Megaspeed · neocloud · Singapore", big="$4.6B", sub="NVIDIA CHIPS REPORTEDLY BOUGHT", bigAt=3.4, card=["On Nvidia's no-sell list since 2025"], cardAt=6.2, fx=[("billion", "stamp")]),
   typ("Huang says he never believed Megaspeed sent chips on to China", fx=[("simple", "beep")]),
   dict(kind="racks", rows=12, flag=4, tag="New York Times report", counter=dict(from_=0, to=28, **{"from": 0}), sub="SERVERS WITH BANNED BLACKWELL CHIPS", bigAt=1.5, fx=[("servers", "alert"), ("family", "stamp")]),
   typ("Senator Warren pushed back hard", fx=[("pushed", "stamp")]),
   dict(**chain(["Nvidia", "Computer makers", "Data centres", "Where tracking gets hard"], hot=[3], gap=3.1), tag="The supply chain, as Huang describes it", fx=[("complexity", "servo")]),
   typ("It was not a lie, Huang said. Warren did not buy his responses.", fx=[("lie", "stamp")]),
 ]),
 dict(id="80d22801", music="signal", accent="#f2c14e", accent2="#9ad1ff", outlet="Reuters / Techmeme", tag="AI principles · King Charles III", scenes=[
   typ("10 principles for AI, signed by Nvidia, Google and Microsoft", fx=[("principles", "stamp")]),
   dict(kind="ring", n=10, hi=3, names=["Nvidia", "Google", "Microsoft"], tag="Dumfries House · Scotland · September", card=["The King gathers AI leaders", "Government and academics help draft the text"], cardAt=2.2, fx=[("scotland", "whoosh")]),
   typ("At Buckingham Palace, the King set out his hopes", fx=[("palace", "beep")]),
   dict(**hub("10 principles", ["Protect the environment", "AI must serve people", "Prudence", "Fairness", "Human dignity"], inward=False), tag="What the text says", fx=[("environment", "beep"), ("dignity", "stamp")]),
   dict(**hub("Dumfries House Principles", ["The Ditchley Foundation", "Tech companies", "Government", "Academics"]), tag="Who wrote them", fx=[("ditchley", "servo")]),
   typ("There had been robust debate and, at times, disagreement", fx=[("debate", "whoosh")]),
   dict(kind="grid", cols=34, rows=20, hi=1, tag="Sir Demis Hassabis · Google DeepMind", card=["People must stay in charge", "AI as a tool for science and progress"], cardAt=1.4, fx=[("charge", "stamp")]),
   typ("A start, not a finish, for AI", fx=[("pledges", "ticks")]),
 ]),
 dict(id="7d9f8972", music="signal", accent="#ff7a8a", accent2="#7be0d0", outlet="MIT Technology Review / STAT", tag="AI and drugs", scenes=[
   typ("AI could make Alzheimer's a relic within a decade, Amodei says", fx=[("captain", "stamp"), ("decade", "ticks")]),
   dict(kind="stack", towers=[["Human testing, typical new drug", 7, True, "7 years"]], tag="MIT Technology Review calls the claim doubtful", fx=[("seven", "ticks"), ("algorithm", "servo")]),
   dict(**chain(["Discovering", "Running factories", "Answering to regulators", "Hiring sales teams"], hot=[0], gap=3.2), tag="Making a drug is more than discovering one", fx=[("factories", "servo"), ("regulators", "stamp")]),
   dict(kind="stack", towers=[["Isomorphic Labs raised", 5, True, "$5B"]], tag="November · no human trials yet", fx=[("billion", "stamp")]),
   typ("Pfizer's research chief takes a different view", fx=[("different", "whoosh")]),
   dict(**hub("Pfizer", ["Drafts documents", "Summarises safety reports from 140 countries", "FLOWR molecule model"]), tag="AI at Pfizer today", fx=[("FLOWR", "beep")]),
   dict(kind="bars", items=[["Promising drugs in late-stage studies, today", 1, False, "1×"], ["Pfizer's aim", 2, True, "2×"]], tag="Chris Boshoff · Pfizer", fx=[("double", "stamp")]),
 ]),
 dict(id="263cebf4", music="foundry", accent="#ffd27a", accent2="#bcd7ff", outlet="Government Accountability Office / Techmeme", tag="Moon economy", scenes=[
   dict(kind="terrain", variant="moon", tag="Government Accountability Office", counter=dict(**{"from": 0}, to=300, pre="$", post="B+"), sub="LUNAR ECONOMY BY 2050, GAO SAYS", bigAt=2.0, fx=[("factories", "servo"), ("billion", "stamp")]),
   typ("That is the Government Accountability Office's headline claim", fx=[("headline", "whoosh")]),
   dict(kind="bars", items=[["Conservative growth", 343, False, "$343B"], ["Accelerated growth", 566, True, "$566B"]], tag="Deloitte study", fx=[("conservative", "beep"), ("accelerated", "stamp")]),
   dict(kind="terrain", variant="moon", bots=True, tag="Helium-3", big="~$500M", sub="SECURED BY ONE COMPANY FOR FUTURE HELIUM-3", bigAt=3.0, fx=[("helium", "beep"), ("million", "stamp")]),
   dict(kind="terrain", variant="moon", tags=["Extreme temperatures", "Radiation", "Dust", "Weak gravity"], tag="The Moon is harsh", fx=[("temperatures", "beep"), ("dust", "debris"), ("gravity", "servo")]),
   dict(kind="terrain", variant="moon", tip=True, tags=["NASA PRIME-1 · 1,300 feet off target"], tag="Last year", card=["Expected: 10 days", "Got: closer to 10 hours"], cardAt=4.2, fx=[("toppled", "debris"), ("hours", "stamp")]),
   typ("Other tests went well, though results overall were mixed", fx=[("spectrometer", "beep")]),
 ]),
 dict(id="705fe42c", music="breach", accent="#3ddc97", accent2="#ffb020", outlet="Techmeme", tag="GPU rental prices", scenes=[
   typ("What does it cost to rent a GPU for an hour?", fx=[("worried", "alert")]),
   dict(kind="ribbon", values=[6.38, 6.5, 6.6, 6.9, 7.4, 7.9, 8.4, 8.92], pre="$", dec=2, fromLabel="3 months ago: $6.38", tag="Nvidia B200 · one hour", fx=[("hour", "ticks"), ("ago", "whoosh")]),
   dict(**hub("Spot prices: fairly steady", ["SemiAnalysis", "Silicon Data", "Ornn"], inward=False), tag="Three index providers", fx=[("steady", "stamp")]),
   typ("A new remote access ban hit a few weeks ago. Ornn saw a slight, one-time dip.", fx=[("ban", "alert")]),
   typ("Silicon Data's head of research saw no impact on demand", fx=[("impact", "stamp")]),
   dict(kind="grid", cols=25, rows=20, hi=100, tag="Short-sellers' estimate", big="20%", sub="OF DATA CENTRE REVENUE TIED TO CHINA, AT MOST", bigAt=2.2, card=["Bank researchers: up to $66 billion in lost sales next year"], cardAt=6.0, fx=[("percent", "stamp"), ("billion", "stamp")]),
   dict(kind="racks", rows=12, flag=2, tag="General Compute", counter=dict(**{"from": 0}, to=1, post=" GW", dec=0), sub="OF COMPUTING POWER MAY COME BACK TO MARKET", bigAt=1.0, fx=[("sizeable", "beep")]),
 ]),
 dict(id="7012cdec", music="breach", accent="#ffd23f", accent2="#4ea8ff", outlet="Techmeme", tag="Ukraine · ground robots", scenes=[
   dict(kind="terrain", variant="field", count=60, tag="October 2026", counter=dict(**{"from": 0}, to=31000), sub="GROUND-ROBOT MISSIONS IN ONE MONTH", bigAt=1.5, fx=[("missions", "stamp"), ("soldiers", "alert")]),
   dict(kind="bars", items=[["January", 7500, False, "7,500+"], ["October", 31000, True, "31,000+"]], tag="Ukraine's Ministry of Defense", fx=[("jump", "whoosh"), ("according", "stamp")]),
   dict(kind="terrain", variant="field", count=22, tags=["Carrying supplies", "Evacuating wounded"], tag="What the robots do", fx=[("supplies", "servo"), ("wounded", "alert")]),
   dict(kind="stack", towers=[["Contracted by July", 22, True, "22,000+"]], tag="Ukraine's procurement agency", card=["Double the number for all of 2025"], cardAt=4.0, fx=[("double", "stamp")]),
   dict(kind="bars", items=[["Contracted by July", 22000, False, "22,000+"], ["Zelenskyy's target", 50000, True, "50,000"]], tag="Target for this year", fx=[("target", "stamp")]),
   dict(kind="terrain", variant="field", count=14, tag="New amphibious class · late 2026", big="24 mi", sub="FIRST REPORTED COMBAT MISSION, LAND AND WATER", bigAt=2.5, fx=[("amphibious", "whoosh"), ("miles", "stamp")]),
   typ("Meanwhile, Russia's invasion has stalled as monthly casualties hit records", fx=[("stalled", "alert")]),
   dict(kind="terrain", variant="field", count=8, tags=["Torn-up terrain"], tag="Still a struggle", fx=[("struggle", "debris")]),
 ]),
 dict(id="f510ebd3", music="foundry", accent="#a98bff", accent2="#ffd166", outlet="Cognition (company announcement) / Techmeme", tag="Cognition · Devin", scenes=[
   typ("Cognition raises over $3 billion at a $78 billion valuation", fx=[("billion", "stamp")]),
   dict(**hub("Cognition", ["Founders Fund", "General Catalyst", "Lightspeed", "Khosla Ventures", "Avenir"]), tag="The round", fx=[("led", "stamp")]),
   dict(kind="ribbon", values=[0.9, 0.95, 1.05, 1.15, 1.25, 1.4], pre="$", post="B", dec=1, fromLabel="September: nearly $0.9B", tag="Yearly revenue pace", fx=[("climbed", "ticks")]),
   dict(kind="bars", items=[["Pull requests merged per day, before", 100, False, "before"], ["Now", 195, True, "+95%"]], tag="Devin · company claim", fx=[("pull", "beep"), ("percent", "stamp")]),
   dict(**hub("Cognition", ["Devin Bots", "Devin Security 2.0", "Up to 40% more cost-efficient sessions"], hot=[0], inward=False), tag="New launches", fx=[("bots", "beep"), ("security", "servo")]),
   dict(kind="stack", towers=[["Engineers at Citi using Devin", 14, True, "14,000"]], tag="Customer claims", card=["Citi saved 30% on tech vendor spend", "Gap won back millions in sales"], cardAt=3.5, fx=[("rolled", "stamp"), ("downtime", "alert")]),
   typ("One Mercor engineer described the effect in their own words", fx=[("engineer", "beep")]),
   typ("These figures are Cognition's own claims, so treat them as such", fx=[("claims", "alert")], hl=1),
 ]),
 dict(id="032360e6", music="breach", accent="#ff6a3d", accent2="#ffd166", outlet="Techmeme", tag="TerraWave · laser drilling", scenes=[
   dict(kind="strata", layers=[["Surface", 1], ["Hard rock", 4], ["Hot rock", 3], ["Superhot rock", 2]], tag="A geothermal startup", counter=dict(**{"from": 0}, to=95, post="%"), sub="DRILLING-COST CUT CLAIMED", bigAt=2.0, fx=[("lasers", "laser"), ("percent", "stamp")]),
   dict(kind="bars", items=[["Typical well, per day", 175, False, "150–200 ft"], ["Laser drill in lab, per day", 3281, True, "about 1 km"]], tag="Lab test · hard rock", fx=[("typical", "beep"), ("kilometre", "stamp")]),
   dict(kind="strata", layers=[["Crust", 3], ["Hot rock", 3], ["Above 400°C", 3]], big="400°C", sub="SUPERCRITICAL WATER · ABOUT 10× THE POWER PER WELL", bigAt=1.8, tag="Why go deep", fx=[("supercritical", "beep"), ("times", "stamp")]),
   typ("TerraWave's chief executive, Hagay Carmi, sets the goal", fx=[("goal", "stamp")]),
   dict(**chain(["Surface laser", "Fibre-optic cable", "Rock broken ahead of the drill head"], hot=[2], gap=3.6), tag="How it works", fx=[("laser", "laser"), ("fibre", "servo")]),
   dict(kind="stack", towers=[["Raised by TerraWave", 22, True, "$22M"]], tag="Led by Square One Labs · field trials next year", fx=[("million", "stamp")]),
   typ("The big question: will lab results hold up in the field?", fx=[("question", "alert")]),
 ]),
 dict(id="575b9c86", music="foundry", accent="#38d6c4", accent2="#ff9f5a", outlet="Techmeme", tag="Baseten · AI cloud", scenes=[
   typ("Baseten raises another $3 billion, six months after its last round", fx=[("billion", "stamp")]),
   dict(kind="bars", items=[["Series G, first tranche", 26, False, "$26B"], ["Series G, second tranche", 30, True, "$30B"]], tag="Valuation", fx=[("tranches", "beep"), ("thirty", "stamp")]),
   dict(**hub("Baseten", ["Sands Capital (lead)", "Altimeter Capital (lead)", "Nvidia", "CapitalG"]), tag="Who invested", fx=[("led", "stamp")]),
   dict(kind="racks", rows=14, flag=3, tag="No servers of its own", counter=dict(**{"from": 0}, to=20, post="+"), sub="CLOUD PROVIDERS IT RENTS CAPACITY FROM", bigAt=2.5, fx=[("infrastructure", "servo"), ("providers", "stamp")]),
   dict(**mesh_("Baseten", ["Cloud A", "Cloud B", "Cloud C", "Cloud D"]), big="99.99%", sub="UPTIME CLAIMED FOR CUSTOMER WORKLOADS", bigAt=3.5, tag="Splitting work across clouds", fx=[("outage", "alert"), ("uptime", "stamp")]),
   dict(**chain(["User", "Nearest data centre", "Data stays in its country"], hot=[1], gap=3.4), tag="A custom software engine", fx=[("nearest", "beep")]),
   dict(kind="grid", cols=30, rows=14, hi=1, tag="Inference service", big="Hundreds", sub="OF MODELS READY TO DEPLOY IN MINUTES", bigAt=2.5, card=["Training service: Loops"], cardAt=1.0, fx=[("Loops", "beep"), ("minutes", "stamp")]),
 ]),
 dict(id="ba7eb5c9", music="signal", accent="#ff7ad9", accent2="#7cf0b8", outlet="TechCrunch AI", tag="Google Labs · Pillowfort", scenes=[
   typ("Google Labs launches Pillowfort, a game builder", fx=[("experiment", "whoosh")]),
   dict(**chain(["Describe the game or upload art", "Guided questions", "Your game"], hot=[2], gap=3.4), tag="How you start", fx=[("describe", "beep"), ("guided", "servo")]),
   dict(**hub("Your game", ["Play", "Edit", "Pinned comments", "Sketch on the canvas"], hot=[0], inward=False), tag="Build together", fx=[("collaborators", "beep")]),
   typ("TechCrunch describes the focus of the experiment", fx=[("focus", "whoosh")]),
   dict(**hub("Finished game", ["Publish with a link", "Remix", "Download as zip"], inward=False), tag="When it is ready", fx=[("publish", "stamp"), ("remix", "beep")]),
   dict(kind="globe", pins=[["India", 21, 78, True], ["Japan", 36, 138, True], ["Mexico", 23, -102, True], ["Nigeria", 9, 8, True], ["Pakistan", 30, 70, True], ["Philippines", 13, 122, True], ["United States", 38, -97, True]], arcs=[], focusFrom=0, focusTo=3, tag="Open now to adults in", big="7 countries", sub="EVERYONE ELSE CAN JOIN A WAITLIST", bigAt=2.5, fx=[("waitlist", "stamp")]),
   dict(**chain(["October · Playground", "Now · Pillowfort", "Soon · publish to Playground"], hot=[1], gap=3.6), tag="Not Google Labs' first gaming experiment", fx=[("playground", "beep")]),
 ]),
]

# a statement is never just words: every scene after the first hook gets a 3D scene behind its words
SWAP = {
 ("28ab3206", 2): dict(kind="grid", cols=34, rows=18, hi=1),
 ("28ab3206", 4): dict(kind="ring", n=8, hi=1),
 ("28ab3206", 6): dict(kind="racks", rows=10, flag=2),
 ("80d22801", 2): dict(kind="globe", pins=[["Buckingham Palace", 51.5, -0.14, True]], arcs=[], focusFrom=0, focusTo=0),
 ("80d22801", 5): dict(kind="ring", n=10, hi=1),
 ("80d22801", 7): dict(kind="ring", n=10, hi=10),
 ("7d9f8972", 4): dict(kind="grid", cols=30, rows=16, hi=1),
 ("263cebf4", 1): dict(kind="terrain", variant="moon"),
 ("263cebf4", 6): dict(kind="terrain", variant="moon", bots=True),
 ("705fe42c", 0): dict(kind="type"),
 ("705fe42c", 3): dict(kind="racks", rows=10, flag=2),
 ("705fe42c", 4): dict(kind="grid", cols=30, rows=16, hi=1),
 ("7012cdec", 6): dict(kind="globe", pins=[["Ukraine", 49, 32, True], ["Russia", 56, 38, False]], arcs=[], focusFrom=0, focusTo=1),
 ("f510ebd3", 6): dict(kind="grid", cols=30, rows=16, hi=1),
 ("f510ebd3", 7): dict(kind="ring", n=8, hi=8),
 ("032360e6", 3): dict(kind="ring", n=8, hi=1),
 ("032360e6", 6): dict(kind="strata", layers=[["Surface", 1], ["Hard rock", 4], ["Hot rock", 3]]),
 ("ba7eb5c9", 3): dict(kind="grid", cols=30, rows=16, hi=1),
}
for _S in STORIES:
    for _i, _sc in enumerate(_S["scenes"]):
        _o = SWAP.get((_S["id"], _i))
        if _o and _o["kind"] != "type":
            _t = _sc.get("text"); _sc.clear(); _sc.update(_o); _sc["text"] = _t
            _sc.setdefault("tag", "")

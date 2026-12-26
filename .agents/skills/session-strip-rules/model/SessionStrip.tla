---- MODULE SessionStrip ----
EXTENDS Naturals, Sequences, FiniteSets

CONSTANT MaxOpen

VARIABLES steps, ask, waits, outcome, held, stuck, open, owed
vars == <<steps, ask, waits, outcome, held, stuck, open, owed>>

Texts == {"A", "B"}
Questions == {"q1?", "q2?"}
Statuses == {"pending", "in_progress", "completed"}
ItemStatuses == Statuses \cup {"deleted", "paused"}
Ids == [plan |-> <<"plan:1", "plan:2">>, task |-> <<"task:1", "task:2">>]
FromApp(s) == s.id \in {Ids.plan[1], Ids.plan[2]}

Step(i, t, s) == [id |-> i, text |-> t, status |-> s]
FirstWith(q, P(_)) ==
  IF \E n \in DOMAIN q : P(q[n])
  THEN CHOOSE n \in DOMAIN q : P(q[n]) /\ \A m \in 1..(n-1) : ~P(q[m])
  ELSE 0

InProgress(s) == s.status = "in_progress"

OnlyCurrent(q) ==
  LET first == FirstWith(q, InProgress)
      kept == IF first = 0 THEN "" ELSE q[first].id
  IN [n \in DOMAIN q |->
        IF InProgress(q[n]) /\ q[n].id # kept THEN [q[n] EXCEPT !.status = "pending"] ELSE q[n]]

Items == [source : {"plan"}, text : Texts \cup {""}, status : ItemStatuses] \cup [source : {"task"}, text : Texts, status : Statuses]
ItemLists == {<<>>} \cup {<<a>> : a \in Items} \cup {<<a, b>> : a \in Items, b \in Items}

FromItems(items) ==
  LET Words(item) == IF item.status = "deleted" THEN "" ELSE item.text
      Standing(item) == IF Words(item) # "" /\ item.status \in Statuses THEN item.status ELSE "pending"
  IN OnlyCurrent([n \in DOMAIN items |-> Step(Ids[items[n].source][n], Words(items[n]), Standing(items[n]))])

Init == steps = <<>> /\ ask = "" /\ waits = 0 /\ outcome = "none" /\ held = FALSE /\ stuck = FALSE /\ open = {} /\ owed = FALSE

Untouched == UNCHANGED <<ask, waits, outcome, held, stuck, open, owed>>

ListWritten == \E items \in ItemLists : steps' = FromItems(items) /\ Untouched

QuestionAsked ==
  \E q \in Questions \ open :
    /\ Cardinality(open) < MaxOpen
    /\ open' = open \cup {q}
    /\ ask' = q
    /\ owed' = TRUE
    /\ UNCHANGED <<steps, waits, outcome, held, stuck>>

QuestionAnswered ==
  \E q \in open :
    /\ open' = open \ {q}
    /\ ask' = ""
    /\ owed' = (open' # {})
    /\ UNCHANGED <<steps, waits, outcome, held, stuck>>

PersonReplied ==
  open = {} /\ ask' = "" /\ owed' = FALSE /\ UNCHANGED <<steps, waits, outcome, held, stuck, open>>

TurnStarted ==
  open = {} /\ waits' = 0 /\ outcome' = "none" /\ stuck' = FALSE /\ UNCHANGED <<steps, ask, held, open, owed>>

TurnFinished ==
  \E q \in Questions \cup {""}, reason \in {"answer", "aborted"} :
    /\ open = {}
    /\ ask' = (IF q # "" THEN q ELSE ask)
    /\ owed' = (owed \/ q # "")
    /\ outcome' = (IF reason = "answer" THEN "checking" ELSE "stopped")
    /\ UNCHANGED <<steps, waits, held, stuck, open>>

WorkCounted ==
  \E n \in {0, 1} : waits' = n /\ UNCHANGED <<steps, ask, outcome, held, stuck, open, owed>>

BoxChanged ==
  \E b \in BOOLEAN : held' = b /\ UNCHANGED <<steps, ask, waits, outcome, stuck, open, owed>>

FailureCounted ==
  \E b \in BOOLEAN : stuck' = b /\ UNCHANGED <<steps, ask, waits, outcome, held, open, owed>>

Unfinished == {n \in DOMAIN steps : steps[n].text # "" /\ steps[n].status # "completed"}
OnLastPlanStep == Cardinality(Unfinished) = 1 /\ \A n \in Unfinished : InProgress(steps[n]) /\ FromApp(steps[n])
CheckedOff ==
  [n \in DOMAIN steps |->
     IF InProgress(steps[n]) THEN [steps[n] EXCEPT !.status = "completed"] ELSE steps[n]]

AnswerJudged ==
  \E verdict \in {"left", "unknown", "done", "none"} :
    /\ outcome' = (IF outcome = "checking" THEN verdict ELSE outcome)
    /\ steps' = (IF outcome = "checking" /\ verdict = "done" /\ OnLastPlanStep THEN CheckedOff ELSE steps)
    /\ UNCHANGED <<ask, waits, held, stuck, open, owed>>

Next ==
  \/ ListWritten
  \/ QuestionAsked \/ QuestionAnswered \/ PersonReplied \/ TurnStarted \/ TurnFinished
  \/ WorkCounted \/ BoxChanged \/ FailureCounted \/ AnswerJudged

Spec == Init /\ [][Next]_vars

Nonblank == {n \in DOMAIN steps : steps[n].text # ""}
Representative(t) ==
  LET Current(s) == s.text = t /\ InProgress(s)
      Waiting(s) == s.text = t /\ s.status = "pending"
      Same(s) == s.text = t
  IN IF FirstWith(steps, Current) # 0 THEN FirstWith(steps, Current)
     ELSE IF FirstWith(steps, Waiting) # 0 THEN FirstWith(steps, Waiting)
     ELSE FirstWith(steps, Same)
Shown == {Representative(steps[n].text) : n \in Nonblank}

NeedsPerson == ask # "" \/ held
Headline(isWorking) ==
  IF NeedsPerson THEN "needs"
  ELSE IF isWorking THEN (IF stuck THEN "stuck" ELSE "working")
  ELSE "resting"

Done == ~NeedsPerson /\ waits = 0 /\ outcome = "done" /\ \A n \in Shown : steps[n].status = "completed"
AllFinished == \A n \in Nonblank : steps[n].status = "completed"
HasCurrent == \E n \in DOMAIN steps : InProgress(steps[n])
IsOpen(s) == s.text # "" /\ s.status # "completed"
MoveMark(n, isWorking) ==
  IF isWorking /\ ((HasCurrent /\ InProgress(steps[n])) \/ (~HasCurrent /\ n = FirstWith(steps, IsOpen)))
  THEN "now"
  ELSE IF steps[n].status = "completed" THEN "done"
  ELSE "planned"

QuestionNeverHidden == owed => ask # ""
NothingShownTwice == \A m, n \in Shown : m # n => steps[m].text # steps[n].text
DoneNeverWithUnfinished == Done => AllFinished
DoneOnlyWhenJudged == Done => waits = 0 /\ outcome = "done"
OneCurrentStep == Cardinality({n \in DOMAIN steps : InProgress(steps[n])}) <= 1
CurrentStepShown ==
  /\ HasCurrent => \E n \in Nonblank : InProgress(steps[n]) /\ MoveMark(n, TRUE) = "now"
  /\ \A n \in Nonblank : MoveMark(n, FALSE) # "now"
PersonBeforeStuck == (owed \/ held) => \A w \in BOOLEAN : Headline(w) = "needs"
StuckOnlyWhileWorking ==
  /\ Headline(FALSE) # "stuck"
  /\ Headline(TRUE) = "stuck" <=> (stuck /\ ~NeedsPerson)
====

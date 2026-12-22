---- MODULE SessionStrip ----
EXTENDS Naturals, Sequences, FiniteSets

CONSTANT MaxOpen

VARIABLES steps, ask, waits, outcome, open, owed
vars == <<steps, ask, waits, outcome, open, owed>>

Ids == {"1", "2"}
Texts == {"A", "B"}
Questions == {"q1?", "q2?"}
Statuses == {"pending", "in_progress", "completed"}
EventStatuses == Statuses \cup {"deleted", ""}
Position == <<"1", "2">>

Step(i, t, s) == [id |-> i, text |-> t, status |-> s]
Range(q) == {q[n] : n \in DOMAIN q}
Has(q, i) == \E s \in Range(q) : s.id = i
FirstWith(q, P(_)) ==
  IF \E n \in DOMAIN q : P(q[n])
  THEN CHOOSE n \in DOMAIN q : P(q[n]) /\ \A m \in 1..(n-1) : ~P(q[m])
  ELSE 0

InProgress(s) == s.status = "in_progress"

OnlyCurrent(q, current) ==
  LET first == FirstWith(q, InProgress)
      kept == IF current # "" THEN current ELSE IF first = 0 THEN "" ELSE q[first].id
  IN [n \in DOMAIN q |->
        IF InProgress(q[n]) /\ q[n].id # kept THEN [q[n] EXCEPT !.status = "pending"] ELSE q[n]]

Items == [text : Texts, status : Statuses \cup {"deleted"}]
ItemLists == {<<>>} \cup {<<a>> : a \in Items} \cup {<<a, b>> : a \in Items, b \in Items}

FromItems(items) ==
  LET raw == [n \in DOMAIN items |->
                Step(Position[n], items[n].text,
                     IF items[n].status \in Statuses THEN items[n].status ELSE "pending")]
      one == OnlyCurrent(raw, "")
  IN [n \in DOMAIN one |->
        IF items[n].status = "deleted" THEN [one[n] EXCEPT !.text = ""] ELSE one[n]]

Moved(q, advance, done, start) ==
  LET finished == [n \in DOMAIN q |->
                     IF n \in done \/ (advance /\ InProgress(q[n]))
                     THEN [q[n] EXCEPT !.status = "completed"] ELSE q[n]]
      Pending(s) == s.text # "" /\ s.status = "pending"
      chosen == IF start \in DOMAIN finished /\ finished[start].text # "" THEN start
                ELSE IF advance THEN FirstWith(finished, Pending) ELSE 0
  IN IF chosen = 0 THEN finished
     ELSE OnlyCurrent([finished EXCEPT ![chosen].status = "in_progress"], finished[chosen].id)

Changed(q, i, t, st) ==
  IF st = "deleted"
  THEN LET Keep(s) == s.id # i IN SelectSeq(q, Keep)
  ELSE LET next == [n \in DOMAIN q |->
                      IF q[n].id = i /\ (q[n].text # "" \/ t # "")
                      THEN Step(i, IF t # "" THEN t ELSE q[n].text,
                                IF st \in Statuses THEN st ELSE q[n].status)
                      ELSE q[n]]
       IN OnlyCurrent(next, IF st = "in_progress" /\ \E s \in Range(next) : s.id = i /\ s.text # "" THEN i ELSE "")

Init == steps = <<>> /\ ask = "" /\ waits = 0 /\ outcome = "none" /\ open = {} /\ owed = FALSE

Untouched == UNCHANGED <<ask, waits, outcome, open, owed>>

ListWritten == \E items \in ItemLists : steps' = FromItems(items) /\ Untouched

PlanMoved ==
  \E advance \in BOOLEAN, done \in SUBSET {1, 2}, start \in {0, 1, 2} :
    steps' = Moved(steps, advance, done, start) /\ Untouched

TaskCreated ==
  \E i \in Ids, t \in Texts :
    steps' = (IF Has(steps, i) THEN steps ELSE Append(steps, Step(i, t, "pending"))) /\ Untouched

TaskChanged ==
  \E i \in Ids, t \in Texts \cup {""}, st \in EventStatuses :
    steps' = Changed(steps, i, t, st) /\ Untouched

QuestionAsked ==
  \E q \in Questions \ open :
    /\ Cardinality(open) < MaxOpen
    /\ open' = open \cup {q}
    /\ ask' = q
    /\ owed' = TRUE
    /\ UNCHANGED <<steps, waits, outcome>>

QuestionAnswered ==
  \E q \in open :
    /\ open' = open \ {q}
    /\ ask' = ""
    /\ owed' = (open' # {})
    /\ UNCHANGED <<steps, waits, outcome>>

PersonReplied ==
  open = {} /\ ask' = "" /\ owed' = FALSE /\ UNCHANGED <<steps, waits, outcome, open>>

TurnStarted ==
  open = {} /\ waits' = 0 /\ outcome' = "none" /\ UNCHANGED <<steps, ask, open, owed>>

TurnFinished ==
  \E q \in Questions \cup {""}, reason \in {"answer", "aborted"} :
    /\ open = {}
    /\ ask' = (IF q # "" THEN q ELSE ask)
    /\ owed' = (owed \/ q # "")
    /\ outcome' = (IF reason = "answer" THEN "checking" ELSE "stopped")
    /\ UNCHANGED <<steps, waits, open>>

WorkCounted ==
  \E n \in {0, 1} : waits' = n /\ UNCHANGED <<steps, ask, outcome, open, owed>>

Unfinished == {n \in DOMAIN steps : steps[n].text # "" /\ steps[n].status # "completed"}
OnLastStep == Cardinality(Unfinished) = 1 /\ \A n \in Unfinished : InProgress(steps[n])
CheckedOff ==
  [n \in DOMAIN steps |->
     IF InProgress(steps[n]) THEN [steps[n] EXCEPT !.status = "completed"] ELSE steps[n]]

AnswerJudged ==
  \E verdict \in {"left", "unknown", "done"} :
    /\ outcome' = (IF outcome = "checking" THEN verdict ELSE outcome)
    /\ steps' = (IF outcome = "checking" /\ verdict = "done" /\ OnLastStep THEN CheckedOff ELSE steps)
    /\ UNCHANGED <<ask, waits, open, owed>>

Next ==
  \/ ListWritten \/ PlanMoved \/ TaskCreated \/ TaskChanged
  \/ QuestionAsked \/ QuestionAnswered \/ PersonReplied \/ TurnStarted \/ TurnFinished
  \/ WorkCounted \/ AnswerJudged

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

Done == ask = "" /\ waits = 0 /\ outcome = "done" /\ \A n \in Shown : steps[n].status = "completed"
AllFinished == \A n \in Nonblank : steps[n].status = "completed"
HasCurrent == \E n \in DOMAIN steps : InProgress(steps[n])
CurrentOnScreen == \E n \in Shown : InProgress(steps[n])

QuestionNeverHidden == owed => ask # ""
NothingShownTwice == \A m, n \in Shown : m # n => steps[m].text # steps[n].text
DoneNeverWithUnfinished == Done => AllFinished
DoneOnlyWhenJudged == Done => waits = 0 /\ outcome = "done"
OneCurrentStep == Cardinality({n \in DOMAIN steps : InProgress(steps[n])}) <= 1
CurrentStepShown == HasCurrent => CurrentOnScreen
====

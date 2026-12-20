---------------------------- MODULE Escrow ----------------------------
EXTENDS Naturals, FiniteSets
CONSTANTS Nodes, Sender, Receiver
ASSUME /\ Sender \in Nodes /\ Receiver \in Nodes /\ Sender # Receiver
VARIABLES a, life, prepared, credits, ack, wire, up, linked
vars == <<a, life, prepared, credits, ack, wire, up, linked>>
Bit(p) == IF p THEN 1 ELSE 0
Busy(i) == Bit(life[i] \in {"open", "committed"})
Init ==
    /\ a = [i \in Nodes |-> 1]
    /\ life = [i \in Nodes |-> "unused"]
    /\ prepared = FALSE /\ credits = 0 /\ ack = FALSE
    /\ wire = {} /\ up = Nodes /\ linked = TRUE

Reserve(i) ==
    /\ i \in up /\ life[i] = "unused" /\ a[i] > 0
    /\ a' = [a EXCEPT ![i] = @ - 1]
    /\ life' = [life EXCEPT ![i] = "open"]
    /\ UNCHANGED <<prepared, credits, ack, wire, up, linked>>

Finish(i, outcome) ==
    /\ i \in up /\ life[i] = "open"
    /\ life' = [life EXCEPT ![i] = outcome]
    /\ a' = [a EXCEPT ![i] = @ + Bit(outcome = "cancelled")]
    /\ UNCHANGED <<prepared, credits, ack, wire, up, linked>>

Prepare ==
    /\ Sender \in up /\ ~prepared /\ a[Sender] > 0
    /\ prepared' = TRUE /\ a' = [a EXCEPT ![Sender] = @ - 1]
    /\ UNCHANGED <<life, credits, ack, wire, up, linked>>

Retry ==
    /\ Sender \in up /\ prepared /\ ~ack
    /\ wire' = wire \cup {"cert"}
    /\ UNCHANGED <<a, life, prepared, credits, ack, up, linked>>

\* Retain a delivered packet to allow arbitrary duplicate delivery.
Accept ==
    /\ linked /\ Receiver \in up /\ "cert" \in wire
    /\ credits' = IF credits = 0 THEN credits + 1 ELSE credits
    /\ a' = [a EXCEPT ![Receiver] = @ + Bit(credits = 0)]
    /\ wire' = wire \cup {"receipt"}
    /\ UNCHANGED <<life, prepared, ack, up, linked>>

Acknowledge ==
    /\ linked /\ Sender \in up /\ "receipt" \in wire
    /\ ack' = TRUE
    /\ UNCHANGED <<a, life, prepared, credits, wire, up, linked>>

Drop(m) ==
    /\ wire' = wire \ {m}
    /\ UNCHANGED <<a, life, prepared, credits, ack, up, linked>>

ToggleNode(i) ==
    /\ up' = IF i \in up THEN up \ {i} ELSE up \cup {i}
    /\ UNCHANGED <<a, life, prepared, credits, ack, wire, linked>>

ToggleLink ==
    /\ linked' = ~linked
    /\ UNCHANGED <<a, life, prepared, credits, ack, wire, up>>

Next ==
    \/ \E i \in Nodes : Reserve(i) \/ Finish(i, "committed")
                         \/ Finish(i, "cancelled") \/ ToggleNode(i)
    \/ Prepare \/ Retry \/ Accept \/ Acknowledge \/ ToggleLink
    \/ \E m \in wire : Drop(m)

RECURSIVE Units(_)
Units(S) == IF S = {} THEN 0 ELSE
            LET i == CHOOSE n \in S : TRUE
            IN a[i] + Busy(i) + Units(S \ {i})
Conservation == Units(Nodes) + Bit(prepared) = Cardinality(Nodes) + credits
Nonnegative == a \in [Nodes -> Nat]
Once == /\ credits \in 0..1 /\ credits <= Bit(prepared) /\ Bit(ack) <= credits
NoReuse == a[Sender] + Busy(Sender) + Bit(prepared) = 1
Lifecycle == \A i \in Nodes :
    /\ life[i] \in {"unused","open","committed","cancelled"}
    /\ a[i] + Busy(i) + Bit(i = Sender /\ prepared) =
       1 + Bit(i = Receiver /\ credits = 1)
LegalStep == \A i \in Nodes :
    \/ life'[i] = life[i]
    \/ life[i] = "unused" /\ life'[i] = "open"
    \/ life[i] = "open" /\ life'[i] \in {"committed","cancelled"}
LegalHistory == [][LegalStep]_vars
=======================================================================

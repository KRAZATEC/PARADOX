--------------------------- MODULE MultiEscrow ---------------------------
EXTENDS Naturals, FiniteSets
CONSTANTS A, B, C, Units, Unsafe
ASSUME /\ Cardinality({A,B,C}) = 3 /\ Units \in Nat /\ Unsafe \in BOOLEAN
Initial == [n \in {A,B,C} |-> IF n=A THEN Units ELSE 0]
Nodes == {A,B,C}
Tx == {"ab","bc"}
Reservations == {"r1","r2"}
Src(t) == IF t = "ab" THEN A ELSE B
Dst(t) == IF t = "ab" THEN B ELSE C
Owner(r) == IF r = "r1" THEN A ELSE B
VARIABLES a, life, prepared, credited, ack, wire, up, linked
vars == <<a,life,prepared,credited,ack,wire,up,linked>>
Bit(p) == IF p THEN 1 ELSE 0
Held(n) == Cardinality({r \in Reservations :
    Owner(r) = n /\ life[r] \in {"open","committed"}})
Accepted == {t \in Tx : credited[t] > 0}
Init ==
    /\ a = [n \in Nodes |-> Initial[n]]
    /\ life = [r \in Reservations |-> "unused"]
    /\ prepared = {} /\ credited = [t \in Tx |-> 0] /\ ack = {}
    /\ wire = {} /\ up = Nodes /\ linked = TRUE
Reserve(r) ==
    /\ Owner(r) \in up /\ life[r] = "unused" /\ a[Owner(r)] > 0
    /\ a' = [a EXCEPT ![Owner(r)] = @ - 1]
    /\ life' = [life EXCEPT ![r] = "open"]
    /\ UNCHANGED <<prepared,credited,ack,wire,up,linked>>
Finish(r,s) ==
    /\ Owner(r) \in up /\ life[r] = "open"
    /\ a' = [a EXCEPT ![Owner(r)] = @ + Bit(s = "cancelled")]
    /\ life' = [life EXCEPT ![r] = s]
    /\ UNCHANGED <<prepared,credited,ack,wire,up,linked>>
Prepare(t) ==
    /\ Src(t) \in up /\ t \notin prepared /\ a[Src(t)] > 0
    /\ a' = [a EXCEPT ![Src(t)] = @ - 1]
    /\ prepared' = prepared \cup {t}
    /\ UNCHANGED <<life,credited,ack,wire,up,linked>>
Send(t) ==
    /\ Src(t) \in up /\ t \in prepared \ ack
    /\ wire' = wire \cup {<<t,"cert">>}
    /\ UNCHANGED <<a,life,prepared,credited,ack,up,linked>>
Accept(t) ==
    /\ linked /\ Dst(t) \in up /\ <<t,"cert">> \in wire
    /\ LET delta == Bit(Unsafe \/ t \notin Accepted)
       IN /\ a' = [a EXCEPT ![Dst(t)] = @ + delta]
          /\ credited' = [credited EXCEPT ![t] = @ + delta]
    /\ wire' = wire \cup {<<t,"receipt">>}
    /\ UNCHANGED <<life,prepared,ack,up,linked>>
Confirm(t) ==
    /\ linked /\ Src(t) \in up /\ <<t,"receipt">> \in wire
    /\ ack' = ack \cup {t}
    /\ UNCHANGED <<a,life,prepared,credited,wire,up,linked>>
Drop(m) ==
    /\ wire' = wire \ {m}
    /\ UNCHANGED <<a,life,prepared,credited,ack,up,linked>>
Toggle(n) ==
    /\ up' = (IF n \in up THEN up \ {n} ELSE up \cup {n})
    /\ UNCHANGED <<a,life,prepared,credited,ack,wire,linked>>
Next ==
    \/ \E r \in Reservations : Reserve(r) \/ Finish(r,"committed") \/ Finish(r,"cancelled")
    \/ \E t \in Tx : Prepare(t) \/ Send(t) \/ Accept(t) \/ Confirm(t)
    \/ \E m \in wire : Drop(m)
    \/ \E n \in Nodes : Toggle(n)
    \/ /\ linked' = ~linked
       /\ UNCHANGED <<a,life,prepared,credited,ack,wire,up>>
Conservation == a[A]+a[B]+a[C]+Held(A)+Held(B)+Held(C)+Cardinality(prepared \ Accepted)
                = Initial[A]+Initial[B]+Initial[C]
Nonnegative == a \in [Nodes -> Nat]
Once == /\ credited \in [Tx -> 0..1] /\ ack \subseteq Accepted /\ Accepted \subseteq prepared
NoReuse == \A n \in Nodes :
    a[n]+Held(n)+Cardinality({t \in prepared : Src(t)=n}) =
    Initial[n]+Cardinality({t \in Accepted : Dst(t)=n})
LegalStep == \A r \in Reservations :
    \/ life'[r] = life[r]
    \/ life[r] = "unused" /\ life'[r] = "open"
    \/ life[r] = "open" /\ life'[r] \in {"committed","cancelled"}
LegalHistory == [][LegalStep]_vars
=============================================================================

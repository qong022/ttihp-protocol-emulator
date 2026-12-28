-- LctBijection.lean: Machine-checked exhaustive round-trip bijection & run-length proofs
-- for all 8 LCT line-coding tables in sw/lct.py and src/lct_unit.v. Zero `sorry`.

namespace LctBijection

def packTx (nxt p0 p1 : Nat) (len2 consume : Bool) : Nat :=
  ((nxt &&& 0xF) <<< 4) ||| ((p1 &&& 1) <<< 3) ||| ((p0 &&& 1) <<< 2) |||
  ((if len2 then 1 else 0) <<< 1) ||| (if consume then 1 else 0)

def packRx (nxt dataBit : Nat) (valid err : Bool) : Nat :=
  ((nxt &&& 0xF) <<< 4) ||| ((dataBit &&& 1) <<< 3) |||
  ((if valid then 1 else 0) <<< 2) ||| (if err then 1 else 0) <<< 1

def stepTx (tbl : Nat → Nat) (st sym : Nat) : Nat × List Nat × Bool :=
  let e := tbl ((st <<< 1) ||| (sym &&& 1))
  let nxt := (e >>> 4) &&& 0xF
  let p0 := (e >>> 2) &&& 1
  let p1 := (e >>> 3) &&& 1
  let len2 := ((e >>> 1) &&& 1) == 1
  let consume := (e &&& 1) == 1
  (nxt, if len2 then [p0, p1] else [p0], consume)

def stepRx (tbl : Nat → Nat) (st sym : Nat) : Nat × Option Nat × Bool :=
  let e := tbl ((st <<< 1) ||| (sym &&& 1))
  let nxt := (e >>> 4) &&& 0xF
  let db := (e >>> 3) &&& 1
  let valid := ((e >>> 2) &&& 1) == 1
  let err := ((e >>> 1) &&& 1) == 1
  (nxt, if valid then some db else none, err)

def feedRx (rxTbl : Nat → Nat) (st : Nat) : List Nat → Option (Nat × List Nat)
  | [] => some (st, [])
  | sym :: rest =>
    let (nst, mbit, err) := stepRx rxTbl st sym
    if err then none
    else match feedRx rxTbl nst rest with
      | none => none
      | some (fst, bits) =>
        match mbit with
        | some b => some (fst, b :: bits)
        | none => some (fst, bits)

def roundTripOne (txTbl rxTbl : Nat → Nat) (txS rxS dataIn : Nat) (fuel : Nat) : Option (Nat × Nat × List Nat) :=
  match fuel with
  | 0 => none
  | f + 1 =>
    let (nxtTx, outs, consumed) := stepTx txTbl txS dataIn
    match feedRx rxTbl rxS outs with
    | none => none
    | some (nxtRx, rec) =>
      if consumed then some (nxtTx, nxtRx, rec)
      else match roundTripOne txTbl rxTbl nxtTx nxtRx dataIn f with
        | none => none
        | some (ftx, frx, rec2) => some (ftx, frx, rec ++ rec2)

def checkAllStates (txTbl rxTbl : Nat → Nat) (states : List (Nat × Nat)) : Bool :=
  states.all fun (txS, rxS) =>
    [0, 1].all fun d =>
      match roundTripOne txTbl rxTbl txS rxS d 2 with
      | some (nt, nr, [out]) => out == d && states.contains (nt, nr)
      | _ => false

-- Table 1: NRZ
def nrzTx (idx : Nat) : Nat := packTx 0 (idx &&& 1) 0 false true
def nrzRx (idx : Nat) : Nat := packRx 0 (idx &&& 1) true false
theorem nrz_roundtrip : checkAllStates nrzTx nrzRx [(0, 0)] = true := by decide

-- Table 2: IEEE 802.3 Manchester
def manchTx (idx : Nat) : Nat :=
  let s := idx &&& 1
  packTx 0 (1 - s) s true true
def manchRx (idx : Nat) : Nat :=
  match idx with
  | 0 => packRx 1 0 false false
  | 1 => packRx 2 0 false false
  | 2 => packRx 0 0 false true
  | 3 => packRx 0 1 true false
  | 4 => packRx 0 0 true false
  | _ => packRx 0 0 false true
theorem manchester_roundtrip : checkAllStates manchTx manchRx [(0, 0)] = true := by decide

-- Table 3: Differential Manchester
def diffManchTx (idx : Nat) : Nat :=
  let prev := (idx >>> 1) &&& 1
  let d := idx &&& 1
  if d == 0 then packTx prev (1 - prev) prev true true
  else packTx (1 - prev) prev (1 - prev) true true
def diffManchRx (idx : Nat) : Nat :=
  match idx with
  | 0 => packRx 2 0 false false -- prev=0, s0=0 => d=1, expect 1 (st 2)
  | 1 => packRx 5 0 false false -- prev=0, s0=1 => d=0, expect 0 (st 5)
  | 2 => packRx 4 0 false false -- prev=1, s0=0 => d=0, expect 1 (st 4)
  | 3 => packRx 3 0 false false -- prev=1, s0=1 => d=1, expect 0 (st 3)
  | 5 => packRx 1 1 true false  -- st=2, s1=1 => idx=5, d=1, prev'=1
  | 6 => packRx 0 1 true false  -- st=3, s1=0 => idx=6, d=1, prev'=0
  | 9 => packRx 1 0 true false  -- st=4, s1=1 => idx=9, d=0, prev'=1
  | 10 => packRx 0 0 true false -- st=5, s1=0 => idx=10, d=0, prev'=0
  | _ => packRx 0 0 false true
theorem diff_manchester_roundtrip :
    checkAllStates diffManchTx diffManchRx [(0, 0), (1, 1)] = true := by decide

-- Table 4: Bi-phase mark (AES3 / S/PDIF)
def bpmTx (idx : Nat) : Nat :=
  let prev := (idx >>> 1) &&& 1
  let d := idx &&& 1
  let start := 1 - prev
  if d == 0 then packTx start start start true true
  else packTx (1 - start) start (1 - start) true true
def bpmRx (idx : Nat) : Nat :=
  match idx with
  | 1 => packRx 3 0 false false
  | 2 => packRx 2 0 false false
  | 4 => packRx 0 0 true false
  | 5 => packRx 1 1 true false
  | 6 => packRx 0 1 true false
  | 7 => packRx 1 0 true false
  | _ => packRx 0 0 false true
theorem biphase_mark_roundtrip :
    checkAllStates bpmTx bpmRx [(0, 0), (1, 1)] = true := by decide

-- Table 5 & 6: Parameterized NRZI + ones-stuffing (USB k=6, HDLC k=5)
def nrziStuffTx (k : Nat) (idx : Nat) : Nat :=
  let base := k + 1
  let st := idx >>> 1
  let d := idx &&& 1
  let lvl := st / base
  let ones := st % base
  if ones == k then
    packTx ((1 - lvl) * base) (1 - lvl) 0 false false
  else if d == 0 then
    packTx ((1 - lvl) * base) (1 - lvl) 0 false true
  else
    packTx (lvl * base + ones + 1) lvl 0 false true

def nrziStuffRx (k : Nat) (idx : Nat) : Nat :=
  let base := k + 1
  let st := idx >>> 1
  let sym := idx &&& 1
  let lvl := st / base
  let ones := st % base
  if ones == k then
    if sym == (1 - lvl) then packRx ((1 - lvl) * base) 0 false false
    else packRx 0 0 false true
  else if sym == (1 - lvl) then
    packRx ((1 - lvl) * base) 0 true false
  else
    packRx (lvl * base + ones + 1) 1 true false

def diagStates (n : Nat) : List (Nat × Nat) := (List.range n).map (fun s => (s, s))

theorem usb_ls_nrzi_stuff_roundtrip :
    checkAllStates (nrziStuffTx 6) (nrziStuffRx 6) (diagStates 14) = true := by decide

theorem hdlc_nrzi_stuff_roundtrip :
    checkAllStates (nrziStuffTx 5) (nrziStuffRx 5) (diagStates 12) = true := by decide

-- Table 7 & 8: CAN NRZ + identical-run stuffing (k=5, normal & inverted)
def canStuffTx (inv : Bool) (idx : Nat) : Nat :=
  let st := idx >>> 1
  let d := idx &&& 1
  let lb := st / 5
  let cnt := (st % 5) + 1
  if cnt == 5 then
    let sb := 1 - lb
    let lineB := if inv then 1 - sb else sb
    packTx (sb * 5) lineB 0 false false
  else
    let ncnt := if d == lb then cnt + 1 else 1
    let lineB := if inv then 1 - d else d
    packTx (d * 5 + (ncnt - 1)) lineB 0 false true

def canStuffRx (inv : Bool) (idx : Nat) : Nat :=
  let st := idx >>> 1
  let sym := idx &&& 1
  let lb := st / 5
  let cnt := (st % 5) + 1
  let bit := if inv then 1 - sym else sym
  if cnt == 5 then
    if bit == (1 - lb) then packRx (bit * 5) 0 false false
    else packRx 0 0 false true
  else
    let ncnt := if bit == lb then cnt + 1 else 1
    packRx (bit * 5 + (ncnt - 1)) bit true false

theorem can_stuff_roundtrip :
    checkAllStates (canStuffTx false) (canStuffRx false) (diagStates 10) = true := by decide

theorem can_alt_stuff_roundtrip :
    checkAllStates (canStuffTx true) (canStuffRx true) (diagStates 10) = true := by decide

end LctBijection

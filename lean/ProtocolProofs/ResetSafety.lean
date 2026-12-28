-- ResetSafety.lean: Formal proof of open-drain electrical safety & PIN_OWNER isolation
-- Mirrors src/pin_crossbar.v verbatim. Zero `sorry`.

namespace ResetSafety

def effPadOut (od : Bool) (_oeSrc valSrc : Bool) : Bool :=
  if od then false else valSrc

def effPadOe (od : Bool) (oeSrc valSrc : Bool) : Bool :=
  if od then (oeSrc && !valSrc) else oeSrc

def uioOe (rst_n rst_sync2 : Bool) (pad_oe : Bool) : Bool :=
  pad_oe && (rst_n && rst_sync2)

def gatedOe (owner src_owner : Nat) (is_lane_or_tape : Bool) (oeSrc : Bool) : Bool :=
  if is_lane_or_tape && (owner != src_owner) then false else oeSrc

/-- Open-drain safety invariant: across ALL reset states and ALL upstream lane outputs,
    an open-drain pin can NEVER drive active HIGH (`!(uio_oe && uio_out)`). -/
theorem od_never_drives_high
    (rst_n rst_sync2 oeSrc valSrc : Bool) :
    !(uioOe rst_n rst_sync2 (effPadOe true oeSrc valSrc) && effPadOut true oeSrc valSrc) = true := by
  cases rst_n <;> cases rst_sync2 <;> cases oeSrc <;> cases valSrc <;> rfl

/-- Raw async reset entry immediately clamps `uio_oe` to false (Hi-Z). -/
theorem reset_entry_clamps_oe (rst_sync2 pad_oe : Bool) :
    uioOe false rst_sync2 pad_oe = false := by
  cases rst_sync2 <;> cases pad_oe <;> rfl

/-- Reset exit stays clamped until 2-FF synchronizer `rst_sync2` releases. -/
theorem reset_exit_sync_clamps_oe (rst_n pad_oe : Bool) :
    uioOe rst_n false pad_oe = false := by
  cases rst_n <;> cases pad_oe <;> rfl

/-- Atomic `PIN_OWNER` prevents any lane/tape from asserting OE on an unowned pin. -/
theorem pin_owner_isolates (owner src_owner : Nat) (oeSrc : Bool)
    (h : owner ≠ src_owner) :
    gatedOe owner src_owner true oeSrc = false := by
  unfold gatedOe
  have hne : (owner != src_owner) = true := by
    simp [bne_iff_ne, h]
  simp [hne]

/-- End-to-end safety combining `PIN_OWNER` + open-drain + raw/sync reset clamp. -/
theorem combined_pad_safety
    (rst_n rst_sync2 : Bool) (owner src_owner : Nat) (od oeSrc valSrc : Bool)
    (h_unowned : owner ≠ src_owner) :
    uioOe rst_n rst_sync2 (effPadOe od (gatedOe owner src_owner true oeSrc) valSrc) = false := by
  rw [pin_owner_isolates owner src_owner oeSrc h_unowned]
  cases rst_n <;> cases rst_sync2 <;> cases od <;> cases valSrc <;> rfl

end ResetSafety

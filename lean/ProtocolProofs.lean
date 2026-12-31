import ProtocolProofs.ResetSafety
import ProtocolProofs.DeadlineCert
import ProtocolProofs.CrcAlgebra
import ProtocolProofs.LctBijection
import ProtocolProofs.IsaTiming
import ProtocolProofs.GeneratedCerts

-- Axiom audit (logged directly into evidence/lean_build.log)
-- Target: ZERO `sorry`, ZERO `Lean.ofReduceBool` / `Lean.trustCompiler`!
#print axioms ResetSafety.od_never_drives_high
#print axioms ResetSafety.combined_pad_safety
#print axioms DeadlineCert.checkBudget_sound
#print axioms DeadlineCert.unbounded_step_rejected
#print axioms CrcAlgebra.crc32_ieee_residual
#print axioms CrcAlgebra.crc5_usb_residual
#print axioms LctBijection.usb_ls_nrzi_stuff_roundtrip
#print axioms IsaTiming.constant_time_all_words
#print axioms IsaTiming.eth10baset_differential_opposition
#print axioms IsaTiming.pwm_deadtime_no_shoot_through

import ProtocolProofs.ResetSafety
import ProtocolProofs.DeadlineCert
import ProtocolProofs.CrcAlgebra
import ProtocolProofs.LctBijection

-- Axiom audit (logged directly into evidence/lean_build.log)
#print axioms ResetSafety.od_never_drives_high
#print axioms ResetSafety.combined_pad_safety
#print axioms DeadlineCert.checkBudget_sound
#print axioms DeadlineCert.unbounded_step_rejected
#print axioms CrcAlgebra.crc32_ieee_residual
#print axioms LctBijection.usb_ls_nrzi_stuff_roundtrip

import Lake
open Lake DSL

package protocol_proofs where
  moreLeanArgs := #[]

@[default_target]
lean_lib ProtocolProofs where
  roots := #[`ProtocolProofs]

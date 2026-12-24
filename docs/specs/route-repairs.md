# G23. Compare the two other extracted logic designs after repair

The [E0092 recheck](../../evidence/E0092-routed-controls/README.md) finds
an antenna diode in each nine-load violation. In the original routes
those nets already drove eight logic loads before antenna repair. Preserve
the diodes and the library rules. Can a local buffer on the long branch
keep the source under its limit? Also address the extension's measured
slew and load issues. Keep every unsuccessful full route in the record.

Use only staged E0072 engines, the existing twenty production inputs,
D43 floorplan, power audit, existing nine input buffers, 8×4 die, 20 ns
constraint and original PDK. Add an explicit experimental step after
the nine audited buffers. Preserve the E0075 local flow's layout checks
and omissions. Check per-corner counts and individual pins. Test each
retained repaired netlist against its source by equivalence and an
inverter control. Compare the dynamic-target workload using exactly
the E0091 pin vectors. No replacement submission, unrelated RTL change,
global optimum or foundry signoff claim.

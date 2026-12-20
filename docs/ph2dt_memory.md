# ph2dt memory adaptation

PyQuakeLoc launches the installed relocDD-py ph2dt implementation through an adapter. Temporary pair arrays use the largest number of phases for one event. The event pairing flag matrix stores 0, 1, and 9 as `uint8`. The reader allocates phase arrays from the observed event-header count plus one. The changes are confined to the ph2dt process and do not change the later LSQR and SVD arrays.

The default `relocate.maximum_pairing_allocation_gb` is 8.0 GiB. This is an estimate of the principal ph2dt arrays plus a 512 MiB allowance. The later relocation solver has its own memory requirements. The workflow stops when the estimate exceeds the configured limit. See `ph2dt_memory_budget.json` in the relocation output and `logs/ph2dt.log` for the calculation.

For 4,000 events and 16 stations, the flag matrix is about 15.3 MiB. With up to 32 P/S picks per event, the temporary pair arrays are about 4 KiB. Use at most one observation per physical station and phase per event as expected by the workflow.

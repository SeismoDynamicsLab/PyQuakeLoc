# Release verification

The general and mainshock packages share the program sources and differ in project presets. Linux Python 3.12 verification covered dependency consistency, stage imports, numerical calls, spawn-based absolute location, downloaded picker inference, the graphical launcher, and the terminal interface. Cached inference was checked locally without downloads. An online test in a Linux VMware guest using SeisBench 0.12.7 listed PhaseNet weights, downloaded `geofon.pt.v2` into an empty cache, and completed three-component inference.

These checks establish that the tested entry points and configurations run. Scientific location accuracy and the complete native macOS workflow require their own validation. The mainshock preset does not bundle waveforms or completed catalogs. ZIP integrity and the per-file SHA-256 manifest are checked before distribution.

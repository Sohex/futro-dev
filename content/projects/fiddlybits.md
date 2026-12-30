---
title: "Fiddlybits"
date: 2026-12-30
description: "Some planetary assembly required."
---

**Status**: In progress. The bones are getting there.

An exoplanet simulator I'm writing from scratch in Julia.
The goal is to be able to specify a planetary system and get everything from
terrain and ocean circulation to vegetation out of the same simulation.

- **Model**: one process, one icosahedral mesh, GPU first with a CPU fallback.
  Each component runs at its own resolution, so doubling the resolution of
  the terrain doesn't mean you have to do the same for the atmosphere.
- **Couple**: the model tracks both sides of each exchange between components.
  If a kilogram of water evaporates out of the ocean, the atmosphere had
  better pick up a kilogram of water.
- **Justify**: if I picked a number because it gave me the right answer
  for Earth, what number do I use for the next planet? I have to account
  for every constant. For a published value that means citing the exact
  equation or table it came from. If all I can justify is a range, that
  uncertainty goes in the results.
- **Verify**: every optimized kernel has a serial reference implementation
  to test against. I also have to spell out what would count as a failure
  before I run the test and show that it catches a known bad result.

Source: [github.com/Sohex/fiddlybits](https://github.com/Sohex/fiddlybits)\
Notes: [Measuring and believing](https://github.com/Sohex/fiddlybits/blob/main/docs/practice.md#measuring-and-believing)

# Changelog

## 1.1.0

Adds mean Jupiter, which 1.0.0 lacked: the mean longitude of Jupiter for Parahita and Āryabhaṭīya at
the place's mean sunrise and for the Sūrya-siddhānta at its own sunrise, at the three places, 500–2025 CE (13,734 files, computed by
jyotirganita 1.0.0), shown in the day and month views and searchable. The page of 1.0.0 already
described mean Jupiter, but its data were packed from a build made before the mean Jupiter files,
so the site showed none and its mean Jupiter search could not run. No other value changes: every
year file of 1.0.0 is unchanged; the search index of the default month rule gains the mean Jupiter
column. The page hides the mean Jupiter search where no method holds it, and the packing tool now
refuses a release that does not cover every method, place and year.
Page fixes (no value changes):
- On wide screens, search results start directly below the Search controls and status message,
  without the empty space that pushed them down when few days were found.
- After a search, the first result is scrolled into view when it would be off screen or under the
  Search box (for example after scrolling down the form), on wide and narrow screens; a search
  re-run while the calendar is open does not scroll the calendar to hidden search results.
- A refused search (no condition, no method, years that do not overlap) no longer leaves the
  previous results on show; a change of methods or options (on Find a day, in the calendar's
  Options, by resetting a chip, or by opening a link with other options) runs a search on show
  again under the new choice.
- Clear stops a search that is still loading, and a newer search replaces an older one; fields
  changed while a search loads do not enter it.
- When a place's data fail to load, the side panel no longer shows the previous place's day.
- A search index that failed to load is tried again at the next search instead of failing until
  the page is reloaded.
- A link with a fractional day or month number gives a clear message instead of a failed load.
- A warning about an earlier link no longer stays on screen after opening a link that works.
- About and cite adds a citation of all versions of the data (its DOI leads to the latest) beside the
  citation of this version, in the BibTeX and RIS files too, and lists those files right after the citations.
- On a narrow screen with the largest text, the Month/Day switch moves to its own line instead of
  being cut off.

## 1.0.0

First version. Days from 500 to 2025 CE at Thrissur, Kozhikode and Thiruvananthapuram, by Parahita,
Āryabhaṭīya, Sūrya-siddhānta and modern astronomy, computed by jyotirganita 1.0.0
(https://doi.org/10.5281/zenodo.23861572).

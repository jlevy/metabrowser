- Diff line-number gutters now reserve explicit left breathing room past the 3 px
  addition/removal bar (`--diff-line-number-pad-start`) and size columns in `ch` using a
  dynamic digit budget (`--diff-line-number-digits`, minimum 4 and expanding for 5+
  digit files) so 3–6 digit line numbers never crowd the change indicator bar.

- Fixed expanded disclosure chevrons in structured YAML/JSON Tree and diff views
  pointing left (180°) instead of down (90°) by removing the duplicate rotation on
  `.srow-chevron` so `.toggle-chevron` is rotated solely by the shared core disclosure
  rule, and added a structural CSS check and Chrome composed-transform assertion to
  prevent double rotation.

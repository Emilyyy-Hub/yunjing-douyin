# Canonical Scene Package test fixtures

This directory is reserved for **synthetic test data only**. Tests build their
small JSON and byte fixtures in an operating-system temporary directory and
label them `data_mode=mock`; nothing here is a production camera result, a
point cloud, a COLMAP reconstruction, or a 3DGS training output.

Fixture rules:

- never mark a fixture as `user_video_real`;
- never place fixtures under `backend/processed`;
- never reuse fixture identifiers for a user task;
- never treat placeholder bytes as an image, point cloud, or Gaussian asset;
- keep fixture paths relative and verify their SHA-256 digests in tests.

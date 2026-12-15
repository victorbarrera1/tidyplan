# Security

tidyplan moves files on people's computers, so safety and security reports matter a lot.

**Please do not open a public issue for a security problem.** Use
[GitHub private vulnerability reporting](https://github.com/victorbarrera1/tidyplan/security/advisories/new)
instead. You should get an answer within a week.

## What tidyplan does to keep your files safe

- It never deletes a file and never overwrites one: a taken name becomes `name (2).ext`, claimed atomically.
- Every destination is checked to stay inside the folder you chose, whether it comes from your rules or a model.
- Links are never followed, and hidden, system and half-downloaded files are skipped.
- A file that changed after the plan was made is not moved.
- Each move is written to a journal before and after it happens, so `tidyplan undo` works even after a crash.
- It refuses to organize your home folder or a drive root unless you pass `--force`.
- Models only see file names, sizes and ages unless you pass `--share-text`.

## Supported versions

Only the latest release gets fixes while tidyplan is below 1.0.

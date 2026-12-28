# Inkling's page

The React and TypeScript page for Inkling. The [main README](../README.md) covers setup.

- `npm run dev`: the page on <http://localhost:5173>. It passes API calls to the server on
  port 7860, so start that first.
- `npm run build`: type-checks, then builds into `dist/`. The server reads it from `static/`
  in the main folder, so copy it there.
- `npm run lint`: checks the code with oxlint.

`src/api/` talks to the server. `src/context/` holds the current chat, the theme and the open
document. `src/components/` has the four tabs and their parts, with the document reader in
`viewer/` and pieces used in several places in `shared/`.

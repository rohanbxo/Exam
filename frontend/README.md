# Studyson's page

The React and TypeScript page for Studyson. The [main README](../README.md) covers setup.

- `npm run dev`: the page on <http://localhost:5173>. It passes API calls to the server on
  port 7860, so start that first.
- `npm run build`: type-checks, then builds into `dist/`. The server reads it from `static/`
  in the main folder, so copy it there.
- `npm run lint`: checks the code with oxlint.

`src/api/` talks to the server, `src/context/` holds the current chat and the theme, and
`src/components/` has one file for each tab, plus the past chats list.

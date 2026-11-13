# Frontend

React 19, TypeScript, Tailwind CSS 4, Vite, TanStack Query, Recharts; tests with Vitest and
Testing Library. Run these commands from the `frontend/` folder.

## Set up once

```bash
npm install
```

## Run it

Start the API first (see `backend/README.md`), then:

```bash
npm run dev
```

Open http://localhost:5173. Vite forwards `/api` to the API on 127.0.0.1:8000, so the browser
sees one address and the API needs no CORS settings (D-059).

## Check it

```bash
npm test             # Vitest: every screen against a fake API, plus the chart, formatting and client units
npm run typecheck    # TypeScript, strict
npm run build        # type-check, then a production build in dist/
```

## Where things are

- `src/api/`: `client.ts` is the one way to call the API (token, error shape, sign-out on 401);
  `types.ts` mirrors the backend's response shapes.
- `src/auth/AuthContext.tsx`: who is signed in, and which screens each role may use.
- `src/components/`: the shell, the status tag, the interval strip, the trend chart, the flag
  and comment lists with their acknowledge dialog (`Review.tsx`), a record as read from a file
  (`RawLine.tsx`), the admin form pieces (`Form.tsx`), the confirm dialog, the pager, the modal,
  the shared loading, error and empty states, and the live region that reads out confirmations.
- `src/pages/`: one file per screen in `docs/WIREFRAMES.md`; the admin screens are in `src/pages/admin/`.
- `src/lib/format.ts`: how values, times and statuses are written on every screen.
- `src/index.css`: the design tokens (colours, type scale, radii), with their reasons.

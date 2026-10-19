# Ayura frontend

Next.js App Router, TypeScript, Tailwind v4. It reads the Charaka Samhita and asks
questions of it; everything it shows comes from the API, which comes from the
text.

This file replaced the `create-next-app` boilerplate, which described none of
this and told the reader to deploy on Vercel. Deployment is
[../deploy.md](../deploy.md): one Linux host, systemd, nginx.

## Running it

The API has to be up first — the frontend holds no data of its own.

```bash
# in one terminal, from the repository root
.venv/bin/uvicorn backend.main:app --reload --port 8000

# in another, here
npm install
npm run dev          # http://localhost:3000
```

`NEXT_PUBLIC_API_URL` says where the API is, and `.env.local` already points at
`http://localhost:8000`. If that port is taken, pass it inline:

```bash
NEXT_PUBLIC_API_URL=http://localhost:8001 npm run dev
```

**It is read at build time, not run time.** `next build` substitutes it into the
bundle, so changing it afterwards needs another build — restarting the process
does nothing. This is the single easiest way to deploy a site that loads, looks
correct, and fails every question with nothing in any log.

## What is where

| | |
|---|---|
| `src/app/` | the routes: `/`, `/explore`, `/explore/[sthana]`, `/explore/[sthana]/[chapter]`, `/about`, `/auth/login`, `/auth/register`, `/history`, `/favorites` |
| `src/components/chat/` | asking a question, the streamed answer, the passages behind it, the feedback control |
| `src/components/explore/` | reading the book by sthana and chapter |
| `src/components/auth/` | the session provider and the sign-in form |
| `src/components/layout/` | the shell, the navigation and the disclaimer |
| `src/lib/api.ts` | the typed client and the SSE parser. Everything server-bound goes through here |

## Things worth knowing before changing it

**The answer streams.** `src/lib/api.ts` parses server-sent events: the passages
arrive first, then the answer a token at a time, then a `done` event carrying the
final text. The `done` text is authoritative — the server repairs citations after
generation, so a client that keeps only the tokens will show a citation the server
has since corrected.

**Colours are tokens, not literals.** `globals.css` defines them on `:root` and
redefines them for dark mode. `--color-saffron` is `#a85512` rather than
something brighter because the original failed WCAG AA at 3.68 against cream; the
contrast audit is part of the test suite, so a prettier colour that fails will
fail CI too.

**Cookies carry the session**, httpOnly and SameSite=Lax, so every request needs
`credentials: "include"`. `api.ts` does that already; a hand-written `fetch` will
silently be signed out.

## Tests

```bash
npm test                 # Vitest + Testing Library, component level
npm run test:e2e         # end to end, chromium/firefox/webkit/phone, with an axe audit
```

The end-to-end suite needs both servers running and `RATE_LIMIT_PER_MINUTE=300`
on the API — at the production 30 it rate-limits itself and fails.

# Feature Contract — `LS-202 C7`: Offline Draft Preservation

- **Feature ID:** `LS-202` (`C7`)
- **Owner:** Developer B
- **Branch:** `feat/C7-offline-drafts`
- **Target:** `integration`
- **Database / Backend Impact:** None. Drafts remain strictly browser-local in IndexedDB until the citizen explicitly submits via `POST /api/v1/grievances`.

---

## 1. Purpose & Privacy Boundary

Citizens writing a grievance on unstable networks or across accidental tab refreshes must not lose unsent work.

- **Local-only storage:** Drafts are stored exclusively in the browser's `IndexedDB` (`loksuno_offline_drafts`) and **never** synced to Supabase automatically.
- **Per-user isolation:** Every draft record is keyed by the authenticated citizen's `userId` (`app.user_profiles.id` / Supabase `auth.users.id`). Signing in with a different citizen account on the same browser never exposes another user's draft.
- **Explicit confirmation preserved:** `confirmedRouting` is intentionally **not** persisted in local drafts. Resuming a draft requires the citizen to review the derived department/SLA and explicitly re-check routing confirmation before calling `POST /api/v1/grievances`.
- **No sensitive tokens or GPS:** Draft records never store access tokens, email addresses, or GPS coordinates.

---

## 2. IndexedDB Schema & DTO (`OfflineGrievanceDraft`)

- **Database:** `loksuno_offline_drafts` (version `1`)
- **Object Store:** `grievance_drafts` (`keyPath: "userId"`)
- **Default TTL:** `7 days` (`604,800,000 ms`) from `savedAt`. Expired drafts are automatically deleted on read.

```ts
export interface OfflineGrievanceDraft {
  schemaVersion: 1
  userId: string
  status: 'LOCAL_DRAFT'
  title: string
  categoryName: string
  categoryId: string
  description: string
  jurisdictionId: string
  locality: string
  savedAt: string   // ISO-8601 UTC timestamp
  expiresAt: string // ISO-8601 UTC timestamp (savedAt + 7 days)
}
```

### Field Constraints (matching backend `CreateGrievanceRequest`)

| Field | Max Length | Sanitization |
|---|---:|---|
| `title` | 200 | ASCII control chars stripped |
| `categoryName` | 160 | ASCII control chars stripped |
| `categoryId` | 32 | ASCII control chars stripped |
| `description` | 5000 | ASCII control chars except `\n` / `\t` stripped |
| `jurisdictionId` | 64 | ASCII control chars stripped |
| `locality` | 200 | ASCII control chars stripped |

If all editable fields become empty/whitespace, any existing draft for that `userId` is removed rather than persisting an empty record.

---

## 3. Lifecycle & Recovery Behaviour

1. **Auto-save (`NewGrievanceScreen`):** Typing or selecting fields debounces a save (~400 ms) to `IndexedDB`. Leaving or unmounting the screen while dirty flushes the draft immediately unless already submitted.
2. **Recovery prompt (`NewGrievanceScreen` & `DashboardScreen`):**
   - If an unexpired `LOCAL_DRAFT` exists for the signed-in `userId`, the UI clearly labels it as **Local draft · Not submitted**.
   - **Resume Draft** populates form fields (leaving routing confirmation unchecked) and continues auto-saving further edits.
   - **Discard Draft** deletes the `IndexedDB` record for `userId` immediately.
3. **Expiry:** Any draft whose `expiresAt <= now` (or malformed `schemaVersion` / mismatched `userId`) is purged automatically on load and never offered for resume.
4. **Submission Cleanup:** Upon `201 Created` from `POST /api/v1/grievances`, the local draft for `userId` is deleted immediately before navigating to `GrievanceDetailScreen`.
5. **Graceful Degradation:** If `IndexedDB` is blocked or unavailable (e.g. restricted private mode), the portal continues operating normally without throwing uncaught errors and informs the user that browser-local draft saving is unavailable.

---

## 4. Owned Files & Integration Seams

- **Feature module (owned by Developer B):**
  - `frontend/src/features/offline-drafts/offlineDraftTypes.ts`
  - `frontend/src/features/offline-drafts/offlineDraftStorage.ts`
  - `frontend/src/features/offline-drafts/useOfflineDraft.ts`
  - `frontend/src/features/offline-drafts/OfflineDraftBanner.tsx`
  - `frontend/src/features/offline-drafts/index.ts`
  - `frontend/src/features/offline-drafts/offlineDrafts.test.tsx`
- **Minimal integration seams:**
  - `frontend/src/features/citizen-portal/CitizenPortal.tsx` (passes `profile.id` and resume state)
  - `frontend/src/features/citizen-portal/DashboardScreen.tsx` (renders dashboard recovery card when draft exists)
  - `frontend/src/features/citizen-portal/NewGrievanceScreen.tsx` (auto-save, recovery prompt, clear on submit)
  - `frontend/src/i18n/locales/{en,hi,mr}.json` (`offlineDraft.*` keys)

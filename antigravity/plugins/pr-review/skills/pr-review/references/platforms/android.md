---
verified: 2026-12-29
sources: inline
---

# Platform pack: Android

Grading criteria for reviewing an Android/Kotlin change. Load this pack when the repo is Android.
It supplies the standards vocabulary that findings cite and the recipes that turn a suspicion into
evidence. The platform-neutral review rules, which cover volatile facts, `Unverified` grading, pragmatism
guardrails and main-safety ownership, live in [`../protocol.md`](../protocol.md) §13 to §16. Their
extensions, which cover root cause not symptom, verification criteria, SHA ancestry and debug-variant
exclusion, live in §17 to §20. All of them apply here too.

For Kotlin changes, also load the [Kotlin language reference](../languages/kotlin.md). It supplies cross-platform domain modeling, boundary and compatibility criteria. This pack adds platform requirements.

## Standards-basis block

Paste this into the review's Standards basis section, then append the verification sentence
(template.md):

```markdown
Findings are graded against the published Android engineering guidance, cited per finding:
**[ARCH-RECS]** Architecture recommendations, https://developer.android.com/topic/architecture/recommendations (SR = strongly recommended, R = recommended) · **[ARCH-GUIDE]** https://developer.android.com/topic/architecture · **[COROUTINES]** Coroutines best practices, https://developer.android.com/kotlin/coroutines/coroutines-best-practices · **[COMPOSE-API]** Compose API guidelines, https://github.com/androidx/androidx/blob/androidx-main/compose/docs/compose-api-guidelines.md · **[COMPOSE-STABILITY]** https://developer.android.com/develop/ui/compose/performance/stability · **[NAV-TYPESAFE]** https://developer.android.com/guide/navigation/design/type-safety · **[EUM-LOADING]** initial-load guidance (cold flow + `stateIn`, not `LaunchedEffect`), https://proandroiddev.com/loading-initial-data-in-launchedeffect-vs-viewmodel-f1747c20ce62 · **[M3-DESIGN]** Material Design 3, https://m3.material.io · **[UI-STANDARDS]** tiered UI design rules, T2 graded Nit · **[WCAG22]** WCAG 2.2 AA · **OWASP MASVS** v2.1.0.
```

## Architecture: official guidance + NowInAndroid

Graded per `[ARCH-RECS]` (**SR** = strongly recommended, **R** = recommended). Verify each in
source, don't assume:

- **Layering (SR):** clearly defined UI layer and data layer. The domain layer is optional (R for big
  apps). Repositories exist **even for a single data source** (SR). Read the actual package/module
  structure and one repository.
- **UI never touches data sources directly (SR):** no DB/DataStore/SharedPreferences/Firebase
  access from Activities/Fragments/Composables. Grep UI-layer packages for data-source imports and
  quote offenders.
- **Unidirectional data flow (SR):** state flows down, events flow up. Each data type has one
  Single Source of Truth that alone mutates it and exposes immutable types.
- **Single-activity app (SR):** count `<activity>` entries in the manifest. Multiple activities is
  a graded finding only if navigation is actually fragmented across them.
- **Navigation route type-safety ([NAV-TYPESAFE]):** open the nav graph and grade how routes **and
  args** are typed. String routes / string-templated paths whose args come back via
  `NavBackStackEntry` with manual `toInt()`/`toBoolean()` casting are a graded finding. The current
  guidance is type-safe destinations, meaning `@Serializable` route objects/data classes + `toRoute<T>()`
  (stable since Navigation 2.8.0). Navigation 3 back stacks of typed route keys satisfy this directly, and Navigation 2
  is not a finding by itself. Migration is its own ticket ([NAV3]). This applies equally to a **home-grown route DSL**: grade whether
  *it* is typed and compile-time checked, not whether it uses the official API. Confirm the API's
  current state at review time (protocol.md §13).
- **Model per layer (R, complex apps):** network/DAO models mapped to simpler layer-local models
  rather than leaked to UI.
- **Offline-first ([NIA]):** local DB as SSOT with remote sync (WorkManager/backoff). This is a benchmark,
  not mandatory. Note where this repo sits.
- **Framework-free lower layers:** ViewModels and below hold no `Context`/`Activity`/UI classes
  (SR) and no `AndroidViewModel` (R).

> **PRAGMATISM GUARDRAILS, DO NOT FLAG ([NIA-1273], [HOUSE]):** NowInAndroid's maintainers defend the optional domain layer, a UI layer that depends directly on the data layer, and module-level dependency inversion. The other items are house choices. Do **not** raise findings for:
> - ViewModels calling repositories directly (no mandatory use-case indirection)
> - use cases without an interface each (interface-per-use-case is Clean-Architecture dogma, not
>   official guidance)
> - a missing/optional domain layer
> - dependency inversion applied at module/object boundaries rather than per architectural layer
> - a consistently applied one-off VM→UI event pipeline, with a buffered channel, lifecycle-aware
>   single-consumer collection and ephemeral effects only, despite the `[ARCH-RECS]` SR (see the
>   events bullet under *State, Compose & coroutines* for what to grade instead).
> Flag the *absence of layering discipline*, not the absence of Clean-Architecture ceremony.

## State, Compose & coroutines

**UI-state exposure ([ARCH-RECS], [EUM-LOADING]):**
- Single `uiState` property per screen, a `StateFlow` built with
  `stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), initial)` (R). The stop timeout keeps
  the upstream alive through a configuration change, so the screen does not refetch.
- **No asynchronous work launched from ViewModel `init {}` or the constructor, and no non-idempotent load from
  `LaunchedEffect` ([STATE-PRODUCTION], [EUM-LOADING], [HOUSE]).** Both are graded findings. The official alternatives are a cold flow
  with `stateIn` or an idempotent `initialize()` the UI calls. A `LaunchedEffect` that calls a non-idempotent load runs
  again when the composable re-enters composition. This is a house standard kept on purpose.
- Collect with `collectAsStateWithLifecycle()`, not `collectAsState()` (SR).
- **One-off VM→UI events are CONTESTED. Do not grade the pattern itself as a violation.**
  [ARCH-RECS] badges "Do not send events from the ViewModel to the UI" **SR**, and that is worth
  telling the author. But SR is defined there as *"implement this practice unless it clashes
  fundamentally with your approach"*, and [EVENT-ANTIPATTERNS], the sole authority behind the row,
  calls its own position *"opinionated"* and closes *"treat this as a guideline and adapt it to your
  requirements as needed"*. It also concedes the mitigation (`Dispatchers.Main.immediate`), rejecting
  it only because no lint check enforces it, which is a tooling gap, not a correctness defect. The ecosystem
  never converged: [KTX-2886], the request for a primitive that would have settled it, is open since
  2021 with the coroutines lead's `Main.immediate` solution as its top answer, and actively-maintained
  MVI frameworks ship the pattern as a first-class API ([ORBIT-SE] caches side effects when nothing is
  listening and collects them lifecycle-aware. FlowMVI `Action` and Ballast ship one too, and so does MVIKotlin `Label`, which is not cached for a late subscriber).
  Google's own samples ([NIA], architecture-samples, socialite) contain no VM→UI event channel at all.
  Cite that as the **exemplar**, never as proof of a defect.
  **What IS reviewable here.** Grade these, not the channel's existence:
  - **Collection that isn't lifecycle-aware**, meaning a bare `collect` in `lifecycleScope.launch`, or a
    `LaunchedEffect` without `repeatOnLifecycle`/`flowWithLifecycle`. `LaunchedEffect` is scoped to the
    **composition, not the lifecycle**, and Compose keeps the composition alive while STOPPED, so the
    effect body runs in the background: `startActivity` is restricted on Android 10+, and navigation lands
    mid-transition. This is the real bug and it has no defenders. Even [EVENT-ANTIPATTERNS]' own straw-man
    example is lifecycle-gated, and Google's recommended state-based navigation still wraps collection in
    `.flowWithLifecycle(lifecycle)` ([VM-EVENTS], [SAFE-COLLECT]).
  - **`MutableSharedFlow(replay = 0)` for events**, which is actually lossy when nothing is collecting.
    `Channel(BUFFERED)` + `receiveAsFlow()` buffers while nothing collects, though a non-immediate
    dispatcher can still drop an event when the collector is cancelled. Keep the two distinct rather than
    lumping them.
  - **More than one collector on a single `Channel`.** `receiveAsFlow()` is single-consumer, so
    collectors split the stream arbitrarily.
  - **Events carrying anything that must survive process death** (payment result, auth outcome). That
    is state, and here the SR is simply right: *"State is, events happen."* A `Channel` cannot survive
    process death. `SavedStateHandle` can.
  - **Imperative UI commands** (`showDialog()`, `showTabletSheet()`) rather than semantic facts
    (`PaymentCompleted`). This is the least contested of the three antipatterns, since the right rendering
    differs by form factor.
  - Sending/collecting off `Dispatchers.Main.immediate` is worth an **N**, citing [KTX-2886].
- ViewModels at screen level only. Reusable components use plain state-holder classes (SR). State
  is hoisted, and composables are kept stateless where practical.

**Compose design system, correctness audit ([JETSNACK], [STREAM-THEME], [EFFECTIVE-COMPOSE], [COMPOSE-API]):**
Open the `:DesignSystem` module (or equivalent) and grade its *correctness*. Presence of a design-system
module is not a pass. It's the highest-value place to get theming, stability, and a11y right (every
screen consumes it). Check:
- **Token propagation:** tokens provided as **`CompositionLocal` snapshot state**
  (`staticCompositionLocalOf` + `CompositionLocalProvider`, JetSnack / stream-video-android pattern) with
  a `Theme.x` accessor + sensible default. **Flag top-level `val x = Manager.y` tokens or a global mutable
  theme singleton captured at class-load**, because a brand/theme switch neither propagates nor recomposes. Grep
  for hardcoded `Color(0xFF...)` / literal `dp`/`sp` outside the theme package and quote offenders.
- **App-level `Theme` wrapper:** a `<App>Theme { }` composable wraps `setContent`, or else components reading
  `MaterialTheme.*` fall through to **stock Material defaults**, not the brand. Note Material 2 vs 3 and
  **dark-theme support** (`darkColors`/`darkColorScheme`, `isSystemInDarkTheme`).
- **Component API guidelines ([COMPOSE-API], [EFFECTIVE-COMPOSE]):** a single `modifier: Modifier =
  Modifier` as the **first optional parameter** (not a field inside a `State` class), applied to the
  **topmost layout node only** and **not reused** across sibling/nested nodes, **slot APIs**
  (`content: @Composable () -> Unit`) over boolean/enum flags, **state hoisting** (no un-hoisted internal
  state), a composable that **emits content XOR returns a value**, and consolidate 5+ styling params into one
  `@Immutable` **style class**.
- **Component stability ([STRONG-SKIPPING], [STABILITY-FIX], [BANES-STABILITY]):** read the Kotlin version first. From
  2.0.20, strong skipping is on by default, so an unstable parameter does not make a composable non-skippable and a
  missing `@Immutable`, `@Stable` or immutable collection is not a finding by itself. Grade a measured problem, such as a
  source that emits new but equal instances every update. Below 2.0.20, grade non-skippable components that take an
  unstable state class, confirmed by compiler metrics.
- **Preview safety:** components render in `@Preview`. Network/image/IO is guarded by `LocalInspectionMode`
  fallbacks. Grade any component/preview catalog (e.g. Showkase) for *coverage*, not mere existence.
- **Component-level accessibility (see Accessibility below):** components bake in correct semantics:
  `Role`/`stateDescription` on toggleable/selectable, a `contentDescription` contract on icon/image
  slots, and `minimumInteractiveComponentSize`/48dp touch targets. A11y is won or lost in the DS.
- Where installed, invoke `compose-slot-api-pattern`, `compose-modifier-and-layout-style`,
  `compose-stability-diagnostics` for the matching sub-checks rather than re-deriving them.

**Compose stability & recomposition ([BANES-STABILITY]):**
- Method, not vibes: run Compose compiler metrics on a **release** build, look for parameters whose
  instances change on every emission, and check for screen-local UI models rather than data-layer types in
  composable signatures. Below Kotlin 2.0.20, also filter restartable-but-not-skippable composables.
  Profile first (JankStats/Perfetto). Recomposition findings without a metric or quoted unstable parameter
  are `Unverified`.

**UI design ([UI-STANDARDS], [M3-DESIGN], [WCAG22]):**
- Grade UI against the tiered design rules, the `design-standards.md` file the toolkit installs (`~/.claude/rules/` on Claude Code, `guidance/` on Codex and Antigravity). The `design-standards` skill carries the sources, rationale and APIs. Cite the rule ID and source key in each finding. T1 breaches grade Blocker or Major by user impact, T2 breaches grade Nit unless the project opts the rule in. Android specifics are AND-1 to AND-7 (colour roles, edge to edge, five window size classes, orientation at target 36, motion scheme, predictive back, adaptive launcher icon), with A11Y-3 for the 48 dp target and A11Y-7 for 200% font scale.

**Coroutines & Flow ([ARCH-RECS], [ARCH-GUIDE], [NIA], [COROUTINES]):**
- Layers communicate via coroutines/Flow (SR). ViewModels receive Flows and launch work in
  `viewModelScope` suspend calls (SR).
- **Main-safety is the data layer's job, not the ViewModel's** ([COROUTINES]): main-safety belongs
  to whichever class does the blocking work. In practice that is the repository/data-source **suspend
  functions**, which move work off the main thread with `withContext(injectedDispatcher)` so callers
  don't have to. A ViewModel launches in `viewModelScope` (= `Dispatchers.Main.immediate`) and calls
  already-main-safe suspend functions. **`withContext(Dispatchers.IO/Default)` inside a ViewModel is
  a smell** that main-safety leaked up from the data layer. **Don't hardcode `Dispatchers`**. Inject
  them (testability). Note: an *injected* IO dispatcher used in a VM is not itself the defect (that
  satisfies "don't hardcode"). The finding is doing main-safety in the VM at all rather than in the
  data layer. Grade it as a minor style issue, not a bug (per the pragmatism guardrails above). Also
  check for `runBlocking`, stored `CoroutineScope`s, `GlobalScope`, and broad `try/catch` around
  suspend calls.
- Data layer exposes streams (NIA convention `get*Stream()` / `observe*()`) rather than one-shot
  snapshots where the UI needs updates.

**Testing ([ARCH-RECS], all SR unless noted):** unit tests for ViewModels (incl. Flows),
repositories, and data sources, plus UI navigation tests. **Prefer fakes over mocks** (`Fake*` naming is
optional). Feed test-coverage findings with these expectations.

**Tests that cannot fail.** A test proves a rule only when some one-line change to the code makes
it fail. For each test of changed logic, name that change, such as 2 swapped flags, a branch routed
to the wrong screen or a removed condition, and apply it in the scratch checkout when a finding or
an approval rests on the test. Also look for an assertion on a fake's own stubbed value, a test
whose result depends on the build machine's locale or time zone, and a preview or fixture that no
longer shows the state it names. Grade by the risk of the path the test claims to cover. It is a
Blocker only when that path is a protocol.md §3 surface such as auth, money or privacy, and Major
otherwise (generic.md "Tests").

**Locale and format ([HOUSE]).** An amount, number or date shown to the user takes an explicit
`Locale` when the screen needs one fixed format, because `String.format`, `DecimalFormat` and
`SimpleDateFormat` without one follow the device locale. A screen that mixes a pinned and an
unpinned format is Major. Ask for one test under a non-English default locale.

**Observability ([PLAY-VITALS]):** when the change adds a user journey or a failure path, check that
failures reach handled-error reporting as non-fatals rather than a swallowed `catch`, and that any
analytics event it declares is actually sent. Fatal-crash reporting alone leaves every non-crashing
failure invisible. Play Vitals collects crash, ANR and startup metrics, and the app instruments the
rest itself.

**Risky-pattern counts ([KOTLIN-NULL-SAFETY], [KOTLIN-CASTS], [KOTLIN-ENUMS], [KOTLIN-SEALED], [COROUTINES]):**
count each pattern on the lines the change adds, leaving out tests and generated code, and list each
new site as `file:line` with the count. A count is a measurement, not a finding. Raise a finding
only for a site that meets the last column, at the severity its effect earns (protocol.md §3).

| Pattern | How to count | A site is a finding when |
|---|---|---|
| `!!` | `!!` in added Kotlin lines | the value can be null at runtime, such as a nullable API result or a platform type. `!!` throws on null ([KOTLIN-NULL-SAFETY]) |
| Unchecked `as` | `as` casts that are not `as?` | the type is not guaranteed, such as a `Bundle` or `Intent` extra or deserialised data. A failed `as` throws ([KOTLIN-CASTS]) |
| `valueOf` or `enumValueOf` on outside text | `valueOf(` with a server, stored or deep-link argument | there is no fallback, so an unknown value throws `IllegalArgumentException` ([KOTLIN-ENUMS]) |
| `else` in a `when` over a sealed type or enum | each added `when` on a sealed or enum subject | it hides a case the code should handle. An exhaustive `when` over a sealed type needs no `else` ([KOTLIN-SEALED]) |
| `GlobalScope` | `GlobalScope.` | always, usually an N. It hardcodes the scope and makes the code hard to test ([COROUTINES]) |
| `runBlocking` | `runBlocking` outside test sources | it can run on the main thread |
| Hardcoded dispatchers | `Dispatchers.IO` and `Dispatchers.Default` outside the dispatcher module | always, usually an N under the main-safety rule (protocol.md §16, [COROUTINES]) |
| New `LiveData` | `MutableLiveData` and `LiveData<` | never by itself. Report the count |


## Security: MASVS v2.1.0 control map (+ Top 10 2024 cross-map)

**Framework ([MASVS], [MASTG]):** OWASP MASVS v2.1.0 is the verification standard (8 groups, 24
controls). MASTG supplies atomic tests (`MASTG-TEST-xxxx`). Cite test IDs
in Refs where known. **Declare the target MAS profile in the review**: L1 = baseline for all apps,
**L2 = defense-in-depth for sensitive-data apps (finance/health, typically the right target here)**, R =
resilience add-on where the threat model warrants it, and P = privacy baseline. Grade each control
Pass/Fail/Partial/Unverified with `file:line` evidence.

| Control | What it requires | Static-check recipe (open & quote) |
|---|---|---|
| STORAGE-1 | Sensitive data stored securely | Where tokens/PII actually live (plain `SharedPreferences`/files/Room = Fail, and external storage writes). Grade against the **current** recommended at-rest approach. **Verify at review time (protocol.md §13). `EncryptedSharedPreferences`/`security-crypto` is deprecated, so its use is a graded finding, not a pass**. The deprecation note points to platform APIs and direct use of Android Keystore, and DataStore encrypted with Tink under a Keystore key fits that (confirm). Plain DataStore does not encrypt. DataStore 1.3.0 adds `AeadSerializer` in the `datastore-tink` artifact. Refs: MASVS-STORAGE-1 · [DATASTORE] · [MASVS] |
| STORAGE-2 | No sensitive-data leakage | `android:allowBackup` + `data_extraction_rules.xml`/`fullBackupContent`, `Log.*`/`Timber`/`println` with sensitive vars, `FLAG_SECURE` on sensitive screens, and **in-memory residency of secrets**. PIN/password/key material held in an immutable `String` stays in the heap until GC and is recoverable from a dump. The target is `CharArray`/`ByteArray` zero-filled in a `finally` immediately after use. Grade the **whole path** (input field → repository → crypto call), not one variable. Where a Compose `TextField`/`String` boundary makes end-to-end wiping impossible, grade the **residency window** and say so. Never give a clean pass, and never propose a fix that can't be built |
| CRYPTO-1 | Strong, correctly-used crypto | `Cipher.getInstance` args (ECB/DES/RC4/NoPadding), MD5/SHA-1 for security, `Random()` vs `SecureRandom`, static IVs |
| CRYPTO-2 | Sound key management | Hardcoded keys/secrets (BuildConfig, constants, high-entropy strings), `AndroidKeyStore` usage and `setUserAuthenticationRequired`. **A secret removed by this change is still in git history**, so the removal closes nothing by itself. Ask whether the credential was rotated (a Q until answered), and grade a committed secret that is still live as a B. Read the PR's own commits as well as the final diff, because a secret added in one commit and removed in the next still ships to everyone who clones the repository. Refs: MASVS-CRYPTO-2 · [MASVS] |
| AUTH-1 | Secure auth/authz protocols | Token issuance/refresh/rotation wiring (pairs with token-refresh trace) and session invalidation on logout |
| AUTH-2 | Secure local authentication | `BiometricPrompt` bound to a `CryptoObject` (not a bare boolean callback), deprecated `FingerprintManager` and PIN hashing |
| AUTH-3 | Extra auth for sensitive ops | Step-up auth before payments/credential changes. Trace one sensitive flow |
| NETWORK-1 | All traffic secured | `android:usesCleartextTraffic` and `network_security_config.xml` (`cleartextTrafficPermitted`, user-cert trust anchors, debug-overrides) + manifest wiring. Reconcile vs hosts the app actually calls |
| NETWORK-2 | Identity pinning (done safely), plus the house check of request integrity for owned endpoints | **Grade in context. MASVS-NETWORK-2 and MAS-L2 list pinning for endpoints the developer controls, while [PINNING] advises most apps against it, so don't reward mere presence or punish mere absence.** _Present_ (`<pin-set>` / OkHttp `CertificatePinner`): verify it covers the **real hosts the app actually calls** (pinning hosts never called = Fail/theatre), has **at least 2 pins, normally on CA keys**, and that **a release can ship the next pin before the old one stops working** ([PINNING]). A `<pin-set expiration>` keeps old installs working but switches pinning off after its date, so treat that date as a release deadline. Pins fetched at runtime over an unpinned channel = Fail. An empty `checkServerTrusted` in a custom `X509TrustManager` = **Blocker**. _Absent_: **not an automatic Fail**. [PINNING] says most apps should rely on default TLS validation and avoid pinning, because a pin mismatch locks out your own users. Also: are **money-movement / credential-change requests signed or attested beyond a bearer token**? Put the rotation plan (which CA keys are pinned, the backup pin, and the release that ships the next pin, per [PINNING]) in the finding's PR comment and `verify_fixed_when`. Refs: MASVS-NETWORK-2 · MASTG-KNOW-0015 · [PINNING] · [MASVS] |
| PLATFORM-1 | Secure IPC | `android:exported` on all components, provider exports, protecting `android:permission`, mutable `PendingIntent` without `FLAG_IMMUTABLE`, intent-redirection (`getIntent()` extras forwarded unvalidated) |
| PLATFORM-2 | Secure WebViews | `setJavaScriptEnabled`, `addJavascriptInterface`, `setAllowFileAccess*`/`UniversalAccess`, `loadUrl` with untrusted input, `setWebContentsDebuggingEnabled` in release |
| PLATFORM-3 | Secure UI usage | **Keyboard cache:** Compose `KeyboardOptions(keyboardType = KeyboardType.Password/NumberPassword, autoCorrectEnabled = false)` and View `InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS` / `IME_FLAG_NO_PERSONALIZED_LEARNING`. Name the sensitive fields you checked and their actual state. **Overlay / tapjacking:** `filterTouchesWhenObscured` **and** `Window.setHideOverlayWindows(true)` (API 31+, needs the `HIDE_OVERLAY_WINDOWS` permission) on windows rendering balances/OTP/PIN. Sensitive data in `AndroidManifest` task snapshots. Screen capture lives in STORAGE-2 (`FLAG_SECURE`), so cross-reference rather than re-checking |
| CODE-1 | Up-to-date platform version | `minSdk`/`targetSdk`. **Look up the current Play target-API requirement + effective date at review time (protocol.md §13), don't assert from memory**. Grade `targetSdk` below it as a **hard Play-update gate** (dated finding, e.g. "targetSdk N required for Play updates from <date>"), not merely "behind". **Also look up the other release rules in force on [PLAY-DEADLINES]**, such as policy declarations, because target API is only one of them. When the change raises `targetSdk`, read that version's behaviour-changes page. From target 37, certificate transparency is on by default and local network access needs the `ACCESS_LOCAL_NETWORK` runtime permission ([ANDROID-17]). Feeds currency findings |
| CODE-2 | Enforced app updates / incident response | In-app update / **force-update** mechanism, and a remote **feature kill-switch** for production incident response (remote-config-gated). For a regulated/fintech app treat absence as a graded finding, and check the mechanism is wired, not just declared. A **certificate-pinning kill-switch** is a specific case of this (see NETWORK-2). It must be **signed/authenticated** (an unauthenticated toggle is a one-switch bypass) and fail back to default PKI trust + CT, never to disabled TLS validation. **Every flag the mechanism publishes needs a consumer.** When the change adds or renames a remote-config flag, grep for a read of it. A flag that is published and read by nothing is worse than an absent one, because an incident responder will reach for it and nothing will happen, so grade it as an M. The same check applies to a maintenance screen or a re-consent version the change adds. |
| CODE-3 | No known-vulnerable components | **Grade the resolved graph, not the declared one** when the change adds or bumps a dependency. Compare `./gradlew :<app>:dependencies --configuration <variant>RuntimeClasspath` before and after, because CVEs arrive mostly through transitive versions the catalog never names. Check the changed coordinates against [OSV], with `osv-scanner` or the OSV `querybatch` API and `pkg:maven/<group>/<artifact>@<version>` purls. **Grade reachability, not the raw list:** a CVE in a code path the app never calls is a currency note, not a vulnerability. A change that adds an **unmanaged** dependency, such as a committed `libs/*.aar` or `*.jar`, a private or vendored Maven repository in `settings.gradle*` or a `force`/`substitute` rule, has no update path and no advisory feed. Grade it as an M at least and ask about its licence. Note whether SCA runs in CI (Renovate, Dependabot, dependency-check). Refs: MASVS-CODE-3 · [OSV] |
| CODE-4 | Input validation | SQL concatenation (`rawQuery`/`execSQL` + `+`), deep-link/`Uri` param handling, unsafe deserialization |
| RESILIENCE-1 | Platform-integrity validation | Device attestation / root-tamper wiring. Read it, don't grep-match. **SafetyNet Attestation is decommissioned (verify current status, protocol.md §13) → any reliance on it is broken, not merely dated. The current mechanism is the Play Integrity API.** Also check verdicts are **enforced server-side**, not client-only (trivially bypassable). Refs: MASVS-RESILIENCE-1 · [PLAY-INTEGRITY] · [MASVS] |
| RESILIENCE-2 | Anti-tampering | Signature/integrity checks and R8 `minifyEnabled` on release |
| RESILIENCE-3 | Anti-static-analysis | `minifyEnabled` on release, then **keep-rule breadth**. A single `-keep class <app.package>.**` undoes most of what R8 would do, so grade the rules a change adds rather than their presence, and ask what each one is for, such as reflective serialization, DI codegen or a vendored AAR. Where the `r8-analyzer` skill is installed, use it for this check. It finds redundant rules, package-wide over-reach and rules that subsume a library's own consumer rules. Also string and asset protection for sensitive constants |
| RESILIENCE-4 | Anti-dynamic-analysis | Debugger/emulator/hook detection, `android:debuggable` and `StrictMode` debug-only |
| PRIVACY-1 | Minimal data/resource access | `<uses-permission>` audit of dangerous permissions vs actual feature need, and `QUERY_ALL_PACKAGES` |
| PRIVACY-2 | Prevent user identification | Device identifiers (`ANDROID_ID`, IMEI, MAC, ad ID) collection & linkage |
| PRIVACY-3 | Transparency | Data-collection disclosure vs actual SDK behavior (analytics/marketing SDKs found in the dependency inventory) |
| PRIVACY-4 | User data control | Deletion and opt-out paths for collected data, and in-app **account deletion** where accounts can be created. Google Play's User Data policy requires an in-app path and a web deletion URL, and it does not accept deactivating, disabling or freezing an account as deletion. When the change touches account or profile flows, verify that deletion removes server-side data, not just the local session, and that any retention carve-out (credit reporting, AML) is disclosed. Refs: MASVS-PRIVACY-4 · [PLAY-USERDATA] |

**Card data ([PCI-DSS]):** when the change displays, stores, logs or transmits cardholder data or
sensitive authentication data, also load [`../pci-dss.md`](../pci-dss.md) and cite the PCI DSS
requirement beside the MASVS control.

**OWASP Mobile Top 10 (2024) cross-map** (check owasp.org for a newer edition before citing it. The Top 10 is the
awareness list, MASVS is the verification standard). Emit as
a compact table pointing each M-risk at the MASVS rows above rather than re-checking:
M1 Credentials→CRYPTO-2/AUTH-1 · M2 Supply Chain→CODE-3 · M3 Auth/Authz→AUTH-1/2/3 ·
M4 Input/Output Validation→CODE-4 · M5 Insecure Communication→NETWORK-1/2 ·
M6 Privacy→PRIVACY-1..4 · M7 Binary Protections→RESILIENCE-1..4 ·
M8 Misconfiguration→PLATFORM-1/STORAGE-2 · M9 Data Storage→STORAGE-1/2 · M10 Crypto→CRYPTO-1/2.

## Accessibility

- **Accessibility ([A11Y]).** A static pass
  can't replace TalkBack, but grade these against the code (a regulated/finance app faces WCAG-grade
  expectations). **Touch targets:** interactive components ≥ 48dp / `Modifier.minimumInteractiveComponentSize()`
  (flag custom icon-only clickables without it. Material components set the minimum size themselves). **`contentDescription` contract:** non-null on meaningful
  icons/images, `null` only for decorative (quote the ratio + offenders on clickable elements).
  **Semantics:** `Role` + `stateDescription` on toggleable/selectable, `mergeDescendants`/
  `clearAndSetSemantics` on composite rows, `heading()`/`paneTitle` for structure, `onClickLabel` on
  clickables whose visible text doesn't describe the action. **Font scaling:** text in `sp` (not `dp`),
  and `maxLines`+ellipsis on scalable text that truncates at large scale. **Custom actions** for
  gesture-only interactions. Anything needing a device pass goes under "Unverified (needs a trace)" with
  the TalkBack / Accessibility-Scanner run that would confirm it.

## Evidence (optional, protocol.md §25)

How to show a visible defect on Android. The ladder, budget, honesty and hygiene rules are in
[`../evidence.md`](../evidence.md). Every method runs in a scratch worktree of the pinned SHA, and
none of its code is committed.

- **Unit test (rung 1).** Drive the real view model with a fake or mocked repository and assert
  the wrong state, such as `isFormValid` true for an address the manual rule rejects. Run it with
  `./gradlew :<module>:test<Variant>UnitTest --tests '<fqcn>'` and keep the assertion failure as
  the `excerpt`.
- **JVM render (rung 2).** Build the real screen from the real view model state in a Robolectric
  test annotated `@GraphicsMode(GraphicsMode.Mode.NATIVE)` (package `org.robolectric.annotation`),
  host the composable in an activity, then draw the activity's decor view into a `Canvas` backed by
  a `Bitmap` and save it as a PNG. In native mode this draws what the device would. Compose's
  `captureToImage` has timed out under Robolectric, so prefer the decor-view draw.
- **Device harness (rung 3).** Add an instrumented test that hosts the real screen composable and
  the real view model, with only the repository mocked (`io.mockk:mockk-android`). Drive it with
  the Compose test APIs (`androidx.compose.ui:ui-test-junit4`, plus `ui-test-manifest` in the
  module that hosts the activity). Capture with
  `InstrumentationRegistry.getInstrumentation().uiAutomation.takeScreenshot()`, which returns a
  `Bitmap`, and compress it to a PNG in `targetContext.filesDir`. Then:
  1. Build and install both APKs with `./gradlew :<module>:installDebug :<module>:installDebugAndroidTest`.
  2. Run the test with `adb shell am instrument -w -e class '<fqcn>#<method>' <test package>/androidx.test.runner.AndroidJUnitRunner`.
     Do not use `connectedAndroidTest`, which uninstalls the APKs when it ends and loses the files.
  3. Pull each file with `adb exec-out run-as <target package> cat files/<name>.png > <local path>`.
     The target package owns `targetContext`. In a library module's test APK it is the test
     package itself. `run-as` works only on a debuggable build.
  4. Uninstall both packages with `adb uninstall`.
- **Defect and control pair.** Capture both states in one test run, then draw the 2 bitmaps side
  by side onto one `Canvas` inside the test before saving. The host needs no image tools.
- **Live journey (rung 4) and recording (rung 5).** Install the PR's debug build and drive it with
  the Android CLI or `adb`. Record with `adb shell screenrecord --time-limit 30 /sdcard/<name>.mp4`,
  pull it with `adb pull`, and delete it from the device.
- **Secure windows.** A window with `FLAG_SECURE` is kept out of screenshots, so a capture of it
  comes back blank or black. Never remove the flag from the app. The harness rungs host the
  composable without the activity that sets the flag, and the caption then says "secure window
  flag not applied in the harness".

## Source registry (canonical URLs for Refs lines)

The sentence each key rests on, and the date it was last confirmed on the live page, are in
[`../source-anchors.md`](../source-anchors.md). Quote the anchor when a citation is disputed.

| Key | Source |
|---|---|
| [ARCH-GUIDE] | https://developer.android.com/topic/architecture |
| [ARCH-RECS] | https://developer.android.com/topic/architecture/recommendations |
| [MODULARIZATION] | https://developer.android.com/topic/modularization (+ /patterns) |
| [NAV-TYPESAFE] | https://developer.android.com/guide/navigation/design/type-safety (+ /type-safe-destinations), `@Serializable` routes + `toRoute<T>()`, stable since Navigation 2.8.0 |
| [NIA] | https://github.com/android/nowinandroid (ArchitectureLearningJourney.md, ModularizationLearningJourney.md) |
| [NIA-1273] | https://github.com/android/nowinandroid/discussions/1273 |
| [JETSNACK] | https://github.com/android/compose-samples/tree/main/Jetsnack + https://developer.android.com/develop/ui/compose/designsystems/custom |
| [STREAM-THEME] | https://getstream.io/blog/designing-effective-compose/ (stream-video-android CompositionLocal theming) |
| [EFFECTIVE-COMPOSE] | https://getstream.io/blog/designing-effective-compose/ + https://getstream.io/blog/jetpack-compose-guidelines/ |
| [COMPOSE-API] | https://github.com/androidx/androidx/blob/androidx-main/compose/docs/compose-api-guidelines.md |
| [COMPOSE-STABILITY] | https://getstream.io/blog/jetpack-compose-stability/ + https://developer.android.com/develop/ui/compose/performance/stability |
| [A11Y] | https://developer.android.com/develop/ui/compose/accessibility (+ /semantics, /testing) |
| [EUM-LOADING] | https://proandroiddev.com/loading-initial-data-in-launchedeffect-vs-viewmodel-f1747c20ce62, a community post that supports the cold-flow form as a preference |
| [STATE-PRODUCTION] | https://developer.android.com/topic/architecture/ui-layer/state-production. Official: do not launch asynchronous operations in the init block. Use a cold flow with `stateIn` or an idempotent `initialize()` |
| [HOUSE] | A deliberate house standard of this toolkit (see the `android-kit` standards references: `ui-events.md`, `jetsnack.md`, `nia.md`). Graded as a finding by design |
| [STRONG-SKIPPING] | https://developer.android.com/develop/ui/compose/performance/stability/strongskipping, default from Kotlin 2.0.20 |
| [STABILITY-FIX] | https://developer.android.com/develop/ui/compose/performance/stability/fix, "you shouldn't attempt to make every composable skippable" |
| [NAV3] | https://developer.android.com/guide/navigation/navigation-3 · migration: https://developer.android.com/guide/navigation/navigation-3/migration-guide |
| [UI-STANDARDS] | The toolkit's `design-standards.md` rule file (shared/guidance/design-standards.md in ai-toolkit), tiered rules with IDs. Sources per key in the design-standards skill, `references/sources.md` |
| [M3-DESIGN] | https://m3.material.io. Cite the page per finding (colour roles, grids and spacing, type scale, motion) |
| [WCAG22] | https://www.w3.org/TR/WCAG22/ (W3C Recommendation, 2024-12-12), cite the success criterion per finding |
| [VM-EVENTS] | https://developer.android.com/topic/architecture/ui-layer/events, the state-based alternatives (`userMessage` + `userMessageShown()`, `flowWithLifecycle`, `dropUnlessResumed`) |
| [EVENT-ANTIPATTERNS] | https://manuelvivo.dev/viewmodel-events-antipatterns (2022-06-01), the authority behind the SR row. Note its own "opinionated" framing, the "adapt it to your requirements" disclaimer, and the conceded `Dispatchers.Main.immediate` mitigation |
| [KTX-2886] | https://github.com/Kotlin/kotlinx.coroutines/issues/2886, Elizarov's `Main.immediate` solution (top-voted). It is **open since Aug 2021**, i.e. the ecosystem never settled this |
| [ORBIT-SE] | https://github.com/orbit-mvi/orbit-mvi/blob/main/website/docs/Core/index.md (+ /Compose/index.md), side effects cached when no observer is listening, collected lifecycle-aware |
| [SAFE-COLLECT] | https://medium.com/androiddevelopers/a-safer-way-to-collect-flows-from-android-uis-23080b1f8bda. Channel-backed flows are not safe to collect without lifecycle awareness |
| [COROUTINES] | https://developer.android.com/kotlin/coroutines/coroutines-best-practices. Main-safety is the data layer's job. Inject dispatchers, and avoid GlobalScope/hardcoded Dispatchers |
| [BANES-STABILITY] | https://chrisbanes.me/posts/composable-metrics/ |
| [PLAY-INTEGRITY] | https://developer.android.com/google/play/integrity/overview, device/app/account integrity verdicts (replaces SafetyNet Attestation, whose calls all fail since 2025-01-31, https://groups.google.com/g/safetynet-api-clients/c/qcMXTCpHReg). Enforce server-side |
| [DATASTORE] | https://developer.android.com/topic/libraries/architecture/datastore, modern replacement for SharedPreferences. Plain DataStore does not encrypt, so encrypt secrets with `datastore-tink` (1.3.0 and later, see the [release notes](https://developer.android.com/jetpack/androidx/releases/datastore)) under a Keystore key (STORAGE-1) |
| [MASVS] | https://mas.owasp.org/MASVS/ (v2.1.0) |
| [MASTG] | https://mas.owasp.org/MASTG/ (cite the version shown on the site at review time), incl. MASTG-KNOW-0015 (cert pinning), MASTG-TEST-0244 (missing pinning, Android) |
| [PINNING] | https://cheatsheetseries.owasp.org/cheatsheets/Pinning_Cheat_Sheet.html, OWASP Pinning Cheat Sheet (when not to pin, at least 2 public-key pins, CA key or leaf key, rotation through a store release) |
| [TOP10-2024] | https://owasp.org/projects/mobile-top-10 |
| [PCI-DSS] | https://www.pcisecuritystandards.org/document_library/, PCI DSS v4.0.1 (June 2024, v4.0 retired 2024-12-31). Cite by requirement number, such as `PCI DSS 4.0.1 Req 3.4.1`. `../pci-dss.md` maps the requirements a card-data change usually touches. Glossary (CHD, SAD, CDE): https://www.pcisecuritystandards.org/glossary/ |
| [KOTLIN-NULL-SAFETY] | https://kotlinlang.org/docs/null-safety.html, `!!` throws on null |
| [KOTLIN-CASTS] | https://kotlinlang.org/docs/typecasts.html, a failed `as` throws and `as?` returns null |
| [KOTLIN-ENUMS] | https://kotlinlang.org/docs/enum-classes.html, `valueOf` throws on an unknown name |
| [KOTLIN-SEALED] | https://kotlinlang.org/docs/sealed-classes.html, exhaustive `when` without `else` |
| [OSV] | https://osv.dev, an open vulnerability database. Its `querybatch` API accepts purls, and `osv-scanner` reads lockfiles directly |
| [PLAY-USERDATA] | https://support.google.com/googleplay/android-developer/answer/13327111, the Play User Data policy. Apps that let users create an account must offer in-app **and** web account deletion |
| [PLAY-DEADLINES] | https://support.google.com/googleplay/android-developer/table/12921780, every upcoming Play policy and release deadline. Look it up at review time |
| [ANDROID-17] | https://developer.android.com/about/versions/17/behavior-changes-17, behaviour changes for apps that target Android 17 |
| [PLAY-VITALS] | https://developer.android.com/google/play/vitals, the crash, ANR and startup metrics Play collects, and what the app must instrument itself |
| [GRADLE-DOCS] | https://docs.gradle.org/current/userguide/best_practices_general.html (+ version_catalogs.html, configuration_cache.html) |
| [AGP-BUILD] | https://developer.android.com/build/optimize-your-build (+ /migrate-to-catalogs, /shrink-code) |
| [BASELINE-PROF] | https://developer.android.com/topic/performance/baselineprofiles/overview |
| [KSP] | https://kotlinlang.org/docs/ksp-overview.html |

<!-- Source links. Keep in sync with the table above (primary URL per key) so [KEY] references
     render as links wherever this pack's content is pasted -->
[ARCH-GUIDE]: https://developer.android.com/topic/architecture
[ARCH-RECS]: https://developer.android.com/topic/architecture/recommendations
[MODULARIZATION]: https://developer.android.com/topic/modularization
[NAV-TYPESAFE]: https://developer.android.com/guide/navigation/design/type-safety
[NIA]: https://github.com/android/nowinandroid
[NIA-1273]: https://github.com/android/nowinandroid/discussions/1273
[JETSNACK]: https://github.com/android/compose-samples/tree/main/Jetsnack
[STREAM-THEME]: https://getstream.io/blog/designing-effective-compose/
[EFFECTIVE-COMPOSE]: https://getstream.io/blog/designing-effective-compose/
[COMPOSE-API]: https://github.com/androidx/androidx/blob/androidx-main/compose/docs/compose-api-guidelines.md
[COMPOSE-STABILITY]: https://developer.android.com/develop/ui/compose/performance/stability
[A11Y]: https://developer.android.com/develop/ui/compose/accessibility
[EUM-LOADING]: https://proandroiddev.com/loading-initial-data-in-launchedeffect-vs-viewmodel-f1747c20ce62
[STATE-PRODUCTION]: https://developer.android.com/topic/architecture/ui-layer/state-production
[HOUSE]: https://github.com/Mark-Hine/ai-toolkit/tree/main/claude/plugins/android-kit/skills/standards/references
[STRONG-SKIPPING]: https://developer.android.com/develop/ui/compose/performance/stability/strongskipping
[STABILITY-FIX]: https://developer.android.com/develop/ui/compose/performance/stability/fix
[NAV3]: https://developer.android.com/guide/navigation/navigation-3
[UI-STANDARDS]: https://github.com/Mark-Hine/ai-toolkit/blob/main/shared/guidance/design-standards.md
[M3-DESIGN]: https://m3.material.io
[WCAG22]: https://www.w3.org/TR/WCAG22/
[VM-EVENTS]: https://developer.android.com/topic/architecture/ui-layer/events
[EVENT-ANTIPATTERNS]: https://manuelvivo.dev/viewmodel-events-antipatterns
[KTX-2886]: https://github.com/Kotlin/kotlinx.coroutines/issues/2886
[ORBIT-SE]: https://github.com/orbit-mvi/orbit-mvi/blob/main/website/docs/Core/index.md
[SAFE-COLLECT]: https://medium.com/androiddevelopers/a-safer-way-to-collect-flows-from-android-uis-23080b1f8bda
[COROUTINES]: https://developer.android.com/kotlin/coroutines/coroutines-best-practices
[BANES-STABILITY]: https://chrisbanes.me/posts/composable-metrics/
[PLAY-INTEGRITY]: https://developer.android.com/google/play/integrity/overview
[DATASTORE]: https://developer.android.com/topic/libraries/architecture/datastore
[MASVS]: https://mas.owasp.org/MASVS/
[MASTG]: https://mas.owasp.org/MASTG/
[PINNING]: https://cheatsheetseries.owasp.org/cheatsheets/Pinning_Cheat_Sheet.html
[TOP10-2024]: https://owasp.org/projects/mobile-top-10
[PCI-DSS]: https://www.pcisecuritystandards.org/document_library/
[KOTLIN-NULL-SAFETY]: https://kotlinlang.org/docs/null-safety.html
[KOTLIN-CASTS]: https://kotlinlang.org/docs/typecasts.html
[KOTLIN-ENUMS]: https://kotlinlang.org/docs/enum-classes.html
[KOTLIN-SEALED]: https://kotlinlang.org/docs/sealed-classes.html
[OSV]: https://osv.dev
[PLAY-USERDATA]: https://support.google.com/googleplay/android-developer/answer/13327111
[PLAY-DEADLINES]: https://support.google.com/googleplay/android-developer/table/12921780
[ANDROID-17]: https://developer.android.com/about/versions/17/behavior-changes-17
[PLAY-VITALS]: https://developer.android.com/google/play/vitals
[GRADLE-DOCS]: https://docs.gradle.org/current/userguide/best_practices_general.html
[AGP-BUILD]: https://developer.android.com/build/optimize-your-build
[BASELINE-PROF]: https://developer.android.com/topic/performance/baselineprofiles/overview
[KSP]: https://kotlinlang.org/docs/ksp-overview.html

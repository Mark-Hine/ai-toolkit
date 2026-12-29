---
verified: 2026-12-29
sources:
  - https://developer.android.com/training/testing/local-tests
  - https://developer.android.com/training/testing/local-tests/robolectric
  - https://developer.android.com/develop/ui/compose/testing
  - https://developer.android.com/develop/ui/compose/testing/migrate-v2
paths:
  - "**/src/test/**"
  - "**/src/androidTest/**"
  - "**/journeys/**"
---

# Tests (Android repos)

- What a change must carry: ViewModel / use case / repository change → unit test in the same module. New or changed screen →
  Compose UI-behaviour test if the repo already has Robolectric + Compose test infra, otherwise previews. Either way, the flow gets a journey.
  Bug fix → failing test first, then the fix, then green. Quote both runs.
- Stack for new tests follows the module. Plain JVM unit tests use JUnit 5 where the module runs the JUnit Platform. Robolectric tests, Compose UI tests (`createComposeRule`, from the `junit4.v2` package where the module's Compose version has it, because the v1 package is deprecated) and instrumented tests run on JUnit 4, through the Vintage engine when a module mixes both. Kotest assertions, MockK and `kotlinx-coroutines-test` (`runTest`, injected `TestDispatcher`) work on either.
  Fakes over mocks for repositories and data sources, with MockK only at true boundaries (SDKs, Android framework).
  No new Mockito/Hamcrest, no `Thread.sleep` and no `runBlocking`. Tests share no static mutable state, because test classes in the same Gradle test process see each other's leftovers.
- Never `@Ignore`, delete, or loosen an assertion to go green. A failing pre-existing test is reported as pre-existing, with the
  project {@project_file}'s known-broken list as the reference. It is not fixed inside another ticket.
- Run the narrowest test while iterating (`./gradlew :<module>:test<Variant>UnitTest --tests '<FQCN>'`). Run the module's unit tests once, before the review step. Never run a whole-project test task without a filter unless the playbook's final step asks for it. A subagent that writes code runs filtered tests only.
  Quote the summary line as evidence.
- Screenshot tests only where the repo already has the tool (Roborazzi, Compose Preview Screenshot Testing, Paparazzi). Adding
  a test framework is its own ticket, done through the `testing-setup` skill, never inside a feature.
- End-to-end: journeys. Repos keep `journeys/<feature>-<flow>.xml` in the Android CLI format (`android-cli` skill,
  `references/journeys.md`). After the emulator build, run the journey for the touched screen by reading `android layout` and
  acting with `android input` selectors, and paste the JSON per-action result. A FAILED action is a finding to report, not
  something to nudge into passing. A ticket that adds a screen adds a journey. Contract, drivers and fallbacks:
  `{@skill android-kit/standards}` → `references/journeys.md`.

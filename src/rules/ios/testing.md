---
verified: 2026-12-29
sources:
  - https://developer.apple.com/documentation/testing
  - https://developer.apple.com/documentation/testing/migratingfromxctest
  - https://developer.apple.com/documentation/xcuiautomation/xcuiapplication/performaccessibilityaudit(for:_:)
paths:
  - "**/*Tests/**"
  - "**/*Tests.swift"
  - "**/*Test.swift"
  - "**/*Spec.swift"
  - "**/journeys/**"
---

# Tests

- Framework per repo, named in its {@project_file_full}: Swift Testing (`@Test`, `#expect`, `#require`, `@Suite`) for new tests
  where the repo has adopted it, otherwise XCTest. Add Quick/Nimble only inside a file that already uses it. UI tests
  (`XCUIApplication`) and performance tests stay in XCTest.
- Async: `async` test functions with `await`, and for callbacks XCTest `fulfillment(of:)` or, in Swift Testing, a checked
  continuation around the completion handler. `confirmation` does not wait, so use it only for events that fire before its
  closure returns. No `sleep`, `Thread.sleep`, `Task.sleep` or generous waits to "let it settle". Inject a `Clock` and advance
  it.
- Tests run in parallel by default (Swift Testing) or per scheme setting: no shared mutable statics, `UserDefaults.standard`
  or Keychain without an isolated suite/service name. Mark truly serial suites `.serialized` and say why.
- Seams: fake the protocol the code depends on (repository, clock, `URLProtocol` stub). Do not hit the network or Keychain.
- Bug fixes start with a failing test that reproduces the report, then the fix, then the same test green. Quote both runs.
- Run targeted: `xcodebuild test -workspace <ws> -scheme "<test scheme>" -destination '<sim>' -only-testing:<Target>/<Suite>`
  using the command form from the project's {@project_file_full}. Summarise with `xcrun xcresulttool get test-results summary`.
  Run the full scheme once, before the review step, and never while iterating. A subagent that writes code runs filtered tests only.
  If the project lists pre-existing failing or non-compiling tests, report them as pre-existing. Do not fix them inside another ticket.
- Add a test for whatever you change in a view model, service or repository, even if the surrounding type has none.
- Only add UI tests when the ticket asks or the project already has that target. Where a UI test exists for the screen,
  add `performAccessibilityAudit()` to it.
- End-to-end: journeys in `journeys/<feature>-<flow>.xml`, which the `ios-verifier` agent runs on the simulator. A ticket that
  adds a screen adds a journey. A FAILED action is a finding to report, not something to nudge into passing. Contract,
  drivers and fallbacks: `{@skill ios-kit/standards}` → `references/journeys.md`.

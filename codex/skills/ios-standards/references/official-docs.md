---
verified: 2026-12-29
sources: inline
---

# Official documentation registry

Canonical URLs for web fetch and citing. The sentence each page is cited for, confirmed against the live page, is in `source-anchors.md`. Apple pages render client-side. If a fetch returns nothing, retry via
`https://developer.apple.com/tutorials/data/documentation/<path>.json` or web search the page title.

## Swift
- API Design Guidelines: https://www.swift.org/documentation/api-design-guidelines/
- The Swift Programming Language, Concurrency (structured tasks, actors, `Task.detached` caveats): https://docs.swift.org/latest/documentation/the-swift-programming-language/concurrency/
- SE-0461 `NonisolatedNonsendingByDefault` and `@concurrent` (implemented, Swift 6.2): https://github.com/swiftlang/swift-evolution/blob/main/proposals/0461-async-function-isolation.md · SE-0466 default actor isolation (implemented, Swift 6.2): https://github.com/swiftlang/swift-evolution/blob/main/proposals/0466-control-default-actor-isolation.md · Swift 6.2 release post: https://www.swift.org/blog/swift-6.2-released/
- New app templates in Xcode 27 set Default Actor Isolation to MainActor and Approachable Concurrency to Yes, as the template files inside Xcode show. An older project keeps its own values, so check its build settings.
- The Basics (optionals, "Force unwrapping a nil value triggers a runtime error"): https://docs.swift.org/latest/documentation/the-swift-programming-language/thebasics/
- Swift 6 / strict-concurrency migration guide (staged, per-module adoption): https://www.swift.org/migration/documentation/migrationguide/
  · enabling complete checking: /swift-6-concurrency-migration-guide/enabledataracesafety · strategy: /swift-6-concurrency-migration-guide/migrationstrategy
- AsyncStream (buffering policy, default unbounded): https://developer.apple.com/documentation/swift/asyncstream · design (SE-0314): https://github.com/swiftlang/swift-evolution/blob/main/proposals/0314-async-stream.md
- swift-format (bundled with the Swift 6 toolchain): https://github.com/swiftlang/swift-format
- SwiftLint (`force_unwrapping` is opt-in, and `force_cast`/`force_try` are on by default): https://github.com/realm/SwiftLint

## SwiftUI
- Managing model data in your app (`@Observable`, `@State`, `@Environment`): https://developer.apple.com/documentation/swiftui/managing-model-data-in-your-app
- Migrating from ObservableObject to `@Observable` (iOS 17+): https://developer.apple.com/documentation/swiftui/migrating-from-the-observable-object-protocol-to-the-observable-macro
- Model data overview (single source of truth): https://developer.apple.com/documentation/swiftui/model-data
- `task(name:priority:file:line:_:)` ("If the task doesn't finish before SwiftUI removes the view or the view changes identity, SwiftUI cancels the task"): https://developer.apple.com/documentation/swiftui/view/task(name:priority:file:line:_:)
- WWDC21 "Discover concurrency in SwiftUI" (`@MainActor` on the observable model): https://developer.apple.com/videos/play/wwdc2021/10019/
- Presentation as data: `alert(_:item:actions:message:)` (Xcode 27 SDK or later, back to iOS 15), `alert(_:isPresented:presenting:actions:message:)` (iOS 15+, the `alert(item:content:)` form is deprecated), `sheet(item:onDismiss:content:)`, `navigationDestination(item:destination:)`
  under https://developer.apple.com/documentation/swiftui/view. The system resets the binding on dismiss.
- `NavigationStack` / `NavigationPath` (programmatic navigation as data): https://developer.apple.com/documentation/swiftui/navigationpath
- Accessibility modifiers: https://developer.apple.com/documentation/swiftui/view-accessibility
- Custom fonts and Dynamic Type (`@ScaledMetric`): https://developer.apple.com/documentation/swiftui/applying-custom-fonts-to-text
- HIG: https://developer.apple.com/design/human-interface-guidelines · Buttons (44×44 pt hit region): /buttons · Alerts (use sparingly): /alerts · Accessibility: /accessibility

## Testing
- Swift Testing (Xcode 16+, `@Test`, `#expect`, `#require`, `@Suite`, parallel by default, `.serialized`): https://developer.apple.com/documentation/testing
- Migrating from XCTest (both frameworks can share a target): https://developer.apple.com/documentation/testing/migratingfromxctest
- XCTest asynchronous tests and expectations: https://developer.apple.com/documentation/xctest/asynchronous-tests-and-expectations
- UI-test accessibility audit (`performAccessibilityAudit`, iOS 17+, module XCUIAutomation): https://developer.apple.com/documentation/xcuiautomation/xcuiapplication/performaccessibilityaudit(for:_:)

## Build
- App Store upcoming requirements (minimum Xcode/SDK to upload, with effective dates. Look the current floor up at review time, never recall it): https://developer.apple.com/news/upcoming-requirements/
- Xcode ↔ macOS ↔ SDK table: https://developer.apple.com/xcode/system-requirements · Xcode release notes: https://developer.apple.com/documentation/xcode-release-notes
- Device Hub, which shows simulators and paired devices from Xcode 27 in place of the Simulator app: https://developer.apple.com/documentation/xcode/managing-your-simulated-and-physical-devices-in-device-hub
- Adding package dependencies (version rules, and commit `Package.resolved`): https://developer.apple.com/documentation/xcode/adding-package-dependencies-to-your-app
- Editing a package dependency as a local package: https://developer.apple.com/documentation/xcode/editing-a-package-dependency-as-a-local-package
- Swift Package Manager: https://www.swift.org/documentation/package-manager/ (`swift package describe|show-dependencies|update`)
- Build settings reference: https://developer.apple.com/documentation/xcode/build-settings-reference
- `xcodebuild` man page (mirror): https://keith.github.io/xcode-man-pages/. `simctl` has no man page, so run `xcrun simctl help`
- CocoaPods: trunk is read-only, so it takes no new pods or versions, and existing builds keep working: https://blog.cocoapods.org/CocoaPods-Specs-Repo/ · install vs update: https://guides.cocoapods.org/using/pod-install-vs-update.html
- Reducing launch time / app size: https://developer.apple.com/documentation/xcode/reducing-your-app-s-launch-time · https://developer.apple.com/documentation/xcode/reducing-your-app-s-size

## Security and privacy
- OWASP MASVS v2.1.0: https://mas.owasp.org/MASVS/ · MASTG: https://mas.owasp.org/MASTG/ · Mobile Top 10 2024: https://owasp.org/projects/mobile-top-10
- OWASP Pinning Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/Pinning_Cheat_Sheet.html
- Keychain Services (accessibility classes, `SecAccessControl`): https://developer.apple.com/documentation/security/keychain-services
- CryptoKit: https://developer.apple.com/documentation/cryptokit · LocalAuthentication: https://developer.apple.com/documentation/localauthentication
- App Transport Security exceptions: https://developer.apple.com/documentation/security/preventing-insecure-network-connections
- Privacy manifests and required-reason APIs: https://developer.apple.com/documentation/bundleresources/privacy-manifest-files
  · SDKs that must ship one: https://developer.apple.com/support/third-party-SDK-requirements/
- App Tracking Transparency: https://developer.apple.com/documentation/apptrackingtransparency · DeviceCheck / App Attest: https://developer.apple.com/documentation/devicecheck
- OSV vulnerability database (reads `Package.resolved` via osv-scanner): https://osv.dev

## Community tooling worth knowing (not Apple, verify before relying on it)
- SwiftUI Agent Skill by Paul Hudson, `twostraws/swiftui-agent-skill`. Catalogue of LLM SwiftUI mistakes (navigation, deprecated APIs, accessibility, performance). Install beside this plugin with `npx skills add https://github.com/twostraws/swiftui-agent-skill --skill swiftui-pro`. The rules here defer to it on SwiftUI API detail. https://github.com/twostraws/swiftui-agent-skill
- AXe, a GPL-3.0 command-line tool (MIT up to 2.0.4) that reads the simulator's accessibility tree and taps, types and swipes by label, identifier or point. 1.8.0 added Xcode 27 support. `ios-verifier` uses it as the journey driver when it is installed, and the kit never installs it. Install with `brew install cameroncooke/axe/axe`. https://github.com/cameroncooke/AXe · commands: https://axe-cli.com/docs/command-reference
- XcodeBuildMCP, now published as MobileBuildMCP, an MCP server and CLI that runs `xcodebuild` and bundles AXe for UI automation. 2.7.0 made its UI automation work on Xcode 27 simulators. Optional. The playbooks work with plain `xcodebuild`, `xcrun simctl` and AXe. https://github.com/getsentry/MobileBuildMCP
- Sosumi, Apple docs, HIG and WWDC transcripts as Markdown for agents, MCP at `sosumi.ai/mcp`. Use when web fetch of developer.apple.com returns the JS shell. https://github.com/nshipster/sosumi.ai
- Xcode 26.3 ships native agent integration over MCP (docs search, project settings, Previews). https://www.apple.com/newsroom/2026/02/xcode-26-point-3-unlocks-the-power-of-agentic-coding/
- Xcode 27's MCP tools, reached through `xcrun mcpbridge` with Xcode running, let agents boot simulators, install and launch apps, synthesise touch events and capture screenshots. The release notes name no tool for these actions, so `ios-verifier` uses them only when they appear in its tool list. https://developer.apple.com/documentation/xcode-release-notes/xcode-27-release-notes
- Tuist skills for work in Tuist-generated projects, and the Tuist MCP server for Tuist data such as test insights, only in Tuist repos. https://tuist.dev/en/docs/guides/features/agentic-coding/mcp
- `xcresulttool`: `xcrun xcresulttool get test-results summary --path <bundle>` is the current form. `get --format json` is deprecated and needs `--legacy`, as `xcrun xcresulttool help get object` says in Xcode 27.
- SwiftFormat/SwiftLint on edit: this plugin's `hooks/swift_lint.py` runs them after each `.swift` edit when the repo has `.swiftformat` or `.swiftlint.yml` and the binary is installed.

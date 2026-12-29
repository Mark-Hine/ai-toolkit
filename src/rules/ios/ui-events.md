---
verified: 2026-09-29
sources:
  - https://developer.apple.com/documentation/swiftui/view/alert(_:ispresented:presenting:actions:message:)
  - https://developer.apple.com/documentation/swiftui/view/alert(_:item:actions:message:)
  - https://developer.apple.com/documentation/swiftui/navigationpath
paths:
  - "**/*ViewModel.swift"
  - "**/*Model.swift"
  - "**/*Screen.swift"
  - "**/*Route.swift"
  - "**/*Routes.swift"
  - "**/*Effect.swift"
  - "**/*Effects.swift"
  - "**/*State.swift"
  - "**/*Router.swift"
  - "**/*Coordinator.swift"
---

# One-shot model → UI events

Canonical code and rationale: `{@skill ios-kit/standards}` skill, `references/ui-events.md`.

- **Screen state** is one `enum State` (`loading` / `loaded(...)` / `error(...)`, plus `empty` where the whole screen can be empty, and `error` with cases when kinds differ)
  on a `@MainActor @Observable` model, `private(set)`, updated directly after `await`, with no `DispatchQueue.main.async`.
- **Navigation, sheets and alerts are data, not events**: typed `enum Route: Hashable` in `path: [Route]` bound to
  `NavigationStack(path:)` with `navigationDestination(for:)`, `sheet: Sheet?` bound to `sheet(item:)`, and `alert: XAlert?` bound to `alert(_:item:actions:message:)` with Xcode 27 or later. An older Xcode uses `alert(_:isPresented:presenting:actions:message:)` through `Binding(isPresent: $model.alert)`. The system resets the binding on dismiss, so the model never clears presentation state by hand.
  The model never imports navigation or UIKit types. One `XRouteView` maps routes to views, and deep links append the same routes.
- **Toasts are app-scoped**: the model calls an injected `ToastPresenter` (`@Observable`, in the environment), and the root view
  renders the queue once. No screen owns toast state, and a toast is never an alert.
- **True one-shot effects** (haptics, scroll-to, focus, `dismiss()`) go through the shared `EventStream<Effect>` (buffered,
  main actor, fresh stream per subscriber), consumed in `.task { for await e in model.effects.events { handle(e) } }` with an
  exhaustive `switch` in the screen. `.task` is cancelled when the view disappears. Buffered effects arrive on re-subscribe.
- **Loading runs in the screen's `.task { await model.load() }`**, never in the model's `init` or `onAppear { Task {} }`.
- **Never**: boolean or optional triggers the model resets after a delay, a `PassthroughSubject`/`AsyncStream` iterated by
  more than one view or after cancellation, a sink `send(Action)` closure as the only API of a content view in new code,
  `NavigationLink(destination:)` for deep-linkable screens, and `UINavigationController` or `dismiss` reached from a model.
- Below iOS 17 (project {@project_file_full}): same shape with `ObservableObject` + `@Published` and `@StateObject`.

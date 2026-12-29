---
verified: 2026-12-29
sources:
  - https://developer.apple.com/design/human-interface-guidelines
  - https://m3.material.io
  - https://www.w3.org/TR/WCAG22/
  - https://developer.android.com/develop/ui
  - https://developer.mozilla.org/en-US/docs/Web
paths:
  - "**/DESIGN.md"
  - "**/*.{css,scss,sass,less}"
  - "**/*.{tsx,jsx,vue,svelte,html}"
  - "**/tailwind.config.{js,cjs,mjs,ts}"
  - "**/ui/**/*.kt"
  - "**/*{Screen,Composable,Component,Theme}*.kt"
  - "**/res/{layout,values,drawable}*/**"
  - "**/*{View,Screen,Theme,Color,Typography}*.swift"
  - "**/*.{xcassets,storyboard,xib}/**"
  - "**/*.svg"
---

# Design standards

Rules for building and reviewing UI on Android, iOS and the web. Every rule has an ID, a tier and a source key.

- `T1` rules trace to Apple HIG, Material 3, WCAG 2.2, Android developer docs or MDN. A breach grades Blocker or Major, by user impact.
- `T2` rules are house preference with a named origin. A breach grades Nit unless the project instructions file opts the rule in by ID.
- Source keys resolve in the design standards skill, `references/sources.md`. The reason for each T2 rule is in `references/rationale.md`. The Compose, SwiftUI and CSS APIs for each rule are in `references/platform-apis.md`.
- A correctness defect stays a defect whatever the tier. A crash, a screen stuck on a spinner after a failure, or an error with no way forward grades as a bug.
- When a rule and its source disagree, the source wins. Report the disagreement.
- IDs are stable. A retired ID is never reused.
- The project's `DESIGN.md` and tokens win over T2 rules and over any design skill, including Anthropic's frontend-design, whose advice applies only where the contract leaves a choice open. They never override a T1 rule.
- An unrequested change to a shared token, shared component or brand asset is a regression against the project's contract, and grades Major whatever the tier.

## Direction

- DIR-1 [T2 Anthropic-FD] Decide the purpose, tone and density of a screen before writing it. Dense utility screens and airy reading screens are both valid. Mixing the two by accident is the failure.
- DIR-2 [T2 Anthropic-FD, Anthropic-FDS] Avoid the looks that models converge on unless the brief or the contract asks for one. They include purple or blue gradients on white, one default sans face for everything, warm cream with a high-contrast serif and a terracotta accent, near-black with one acid-green or vermilion accent, broadsheet hairlines with zero radius, identical rounded cards with one radius and one soft shadow, and a hero of a big number, a small label and a gradient.
- DIR-3 [T2 House] Use a gradient only when the brand or the content motivates it, such as a brand surface in the design system or a scrim that keeps text legible over an image. Build it once as a design-system component and reuse it. JetSnack's gradient buttons and surfaces meet this rule.
- DIR-4 [T2 House, Anthropic-FDS] Structure carries information. Use numbered markers only for a real sequence, such as steps or a timeline, and a label, badge, divider or border only when it tells the reader something. Avoid template chrome such as a tracked-out capital label over every heading, one accented word in a headline, middle-dot meta strings, a monospace face for small labels and an arrow on every link. No decorative glow borders and no emoji used as bullets.
- DIR-5 [T2 House] Do not nest cards inside cards. Group related content with spacing, type hierarchy and a background change before adding a container. A container gets one border or one elevation, with a radius from the design system.
- DIR-6 [T2 Tuch-2012] Make a product distinctive through type, colour, imagery, iconography and voice. Keep navigation, layout and controls conventional for the platform, because people rate simple, familiar layouts as the most appealing.
- DIR-7 [T2 HIG-MOTION, Anthropic-FDS] Add motion only to answer a person's action, to show what changed, or to mark one moment on a screen. Do not animate the entrance of every section or the hover and press state of every card, avoid custom motion on interactions that happen often, and never make people wait for an animation to finish.

## Design system

- SYS-1 [T2 Google-DM, Vercel-DM] Keep the design contract in a `DESIGN.md` in Google's DESIGN.md format, at the root unless the project instructions name another path, and reference it from the project instructions file. Read it before changing UI, tokens, components or brand assets.
- SYS-2 [T2 House, Vercel-DM] Classify each UI change before writing it as use (the contract as it is), extend (a new token, variant or component) or change (an existing one altered). Extend and change update `DESIGN.md` in the same change. A change to a shared token, shared component or brand asset first needs the user's approval of a before and after board of the screens it affects.
- SYS-3 [T2 Vercel-DM] Encode each repeated design correction where it is enforced, preferring a token or stylesheet constraint, then a lint rule, then a `DESIGN.md` Do or Don't.

## Spacing

- SPC-1 [T1 M3-SPACING] On Android, spacing follows the Material 3 8 dp scale. Layouts and components may also use the Material values between the multiples of 8, such as 2, 4, 6 and 10 dp. Values come from the project's spacing tokens.
- SPC-2 [T1 HIG-LAYOUT] HIG defines no spacing grid for iOS. Respect the system layout margins, the safe area and the default spacing of stacks and lists.
- SPC-3 [T2 House] On iOS and the web, keep custom spacing on a 4 or 8 unit token scale. Native components keep their built-in spacing and are not adjusted to fit the scale.
- SPC-4 [T2 House] Group by proximity. Related items sit 4 to 8 units apart, distinct items inside a component 12 to 16, and unrelated sections 24 or more.
- SPC-5 [T2 House] Every spacing value in layout code comes from a token. A literal such as 11 or 23 is a finding.

## Typography

- TYP-1 [T1 HIG-TYPOGRAPHY, M3-TYPE] Use the platform type scale. iOS uses the built-in text styles so Dynamic Type works. Android uses the Material 3 type roles through the project theme. Hierarchy comes from the roles the scale defines, so do not impose a size ratio between headings and body text.
- TYP-2 [T2 Anthropic-FD] Choose a display face only when the brand calls for it, and ship it through the design system with text scaling intact. The system face with defined roles is a deliberate choice.
- TYP-3 [T2 Bringhurst, Butterick, WCAG-1.4.8] Keep body text at 45 to 75 characters per line where the layout is wide enough to exceed it. Butterick's 45 to 90 is the outer bound. WCAG 1.4.8 caps lines at 80 characters at level AAA.
- TYP-4 [T1 HIG-TYPOGRAPHY, M3-TYPE] Keep the leading that each platform text style defines, or adjust it only through the platform's own options, such as loose and tight leading on iOS. Do not force a fixed line-height ratio onto native styles.
- TYP-5 [T1 WCAG-1.4.12] On the web, content survives a user setting line height to 1.5, paragraph spacing to 2, letter spacing to 0.12 and word spacing to 0.16 times the font size.

## Screen states

- STA-1 [T2 Hurff] Every data-driven screen designs loading, loaded, empty and error. It adds partial only where the screen shows cached or offline data.
- STA-2 [T2 House] Model the states with the platform rules. Android uses one sealed `UiState` and iOS one `enum State`. Empty is its own case when the screen can be empty. Partial is a case or flag on the loaded data.
- STA-3 [T2 House] Loading shows a skeleton that matches the loaded layout, or a small progress indicator for secondary content. No full-screen blocking spinner for content that arrives in parts.
- STA-4 [T2 House] Loaded handles long and short content, with truncation or wrapping decided for each text field.
- STA-5 [T2 House] Empty says why nothing is shown and offers the next action.
- STA-6 [T2 House] Error says what failed in plain words and offers a recovery action such as Retry. No raw error codes or stack traces.
- STA-7 [T2 House] Partial keeps the cached data on screen and shows a small banner or badge saying it may be out of date.

## Copy

- COPY-1 [T2 HIG-WRITING, Anthropic-FDS] Name things in the words people use for them, not in system terms, and keep one term for each thing across the product. Write "notifications", not "webhook config". Leave out jargon and the word "we".
- COPY-2 [T2 HIG-WRITING, Anthropic-FDS] Label a button or link with a verb that says what happens, such as "Save changes" instead of "Submit" or "Click here". Keep the verb through the flow, so "Publish" ends in "Published", and label the steps of a multi-screen flow the same way.
- COPY-3 [T2 M3-WRITING, HIG-WRITING] On Android, use sentence case for all UI text, including titles, menu items and buttons. On iOS, choose title or sentence case for each element type and apply it everywhere. On the web, follow the contract, and use sentence case when it says nothing.
- COPY-4 [T2 HIG-WRITING] Show an error next to what caused it and say how to fix it, without blame or interjections such as "Oops". Write "Choose a password with at least 8 characters", not "Invalid password". STA-6 covers the error state itself.

## Accessibility

- A11Y-1 [T1 WCAG-1.4.3, HIG-ACCESSIBILITY] Text contrast is at least 4.5:1. Large text, 18 pt or 14 pt bold and above, needs at least 3:1. Inactive controls, pure decoration, incidental text in a picture and logos are exempt.
- A11Y-2 [T1 WCAG-1.4.11] Controls, focus indicators and meaningful graphics have at least 3:1 contrast against adjacent colours. Inactive controls, browser controls the author has not restyled, and graphics that must look a certain way, such as logos, are exempt.
- A11Y-3 [T1 AND-A11Y] Android touch targets are at least 48 by 48 dp, padded when the visual element is smaller.
- A11Y-4 [T1 HIG-BUTTONS, HIG-ACCESSIBILITY] iOS buttons have a hit region of at least 44 by 44 pt. The HIG minimum for any control is 28 by 28 pt.
- A11Y-5 [T1 WCAG-2.5.8] Web pointer targets are at least 24 by 24 CSS px, or meet a WCAG 2.5.8 exception, which are spacing, an equivalent control, a target in a line of text, an unmodified browser control and an essential presentation.
- A11Y-6 [T2 WCAG-2.5.5] Touch layouts on the web aim for 44 by 44 CSS px, the AAA size.
- A11Y-7 [T1 WCAG-1.4.4, HIG-ACCESSIBILITY, AND-FONT-SCALE] Text scales to 200% without clipping, overlap or lost content. Check the largest accessibility text size on iOS and 200% font scale on Android.
- A11Y-8 [T1 WCAG-4.1.2, HIG-ACCESSIBILITY, AND-A11Y] Every interactive element has a name and role that a screen reader announces. Decorative images and icons are hidden from assistive technology.
- A11Y-9 [T1 HIG-ACCESSIBILITY, AND-ANIM-SCALE, MDN-REDUCED-MOTION] Honour the system reduced-motion setting. That is Reduce Motion on iOS, Remove animations on Android and `prefers-reduced-motion` on the web. Replace large movement, zoom and parallax with fades or instant changes. WCAG 2.3.3 asks for this at AAA.

## Android

- AND-1 [T1 M3-COLOR] Colours come from Material 3 colour roles through the project theme. No raw colour values in UI code.
- AND-2 [T1 AND-EDGE] Draw edge to edge and handle system bar, IME and display cutout insets.
- AND-3 [T1 AND-WSC, AND-ADAPTIVE] Adapt layout to the width window size classes. They are Compact under 600 dp, Medium 600 to 839 dp, Expanded 840 to 1199 dp, Large 1200 to 1599 dp and Extra-large 1600 dp and wider. Large and Extra-large are reported only when the app asks for them, through the V2 window info function from Material 3 adaptive 1.3 or the opt-in parameter in 1.2.
- AND-4 [T1 AND-16-LARGE] Do not rely on orientation or resizability locks on large screens. From target SDK 36, Android ignores orientation, resizability and aspect-ratio restrictions on displays with a smallest width of 600 dp or more. The temporary opt-out ends at target SDK 37. Games, identified by their app category, and displays below 600 dp smallest width keep the manifest value.
- AND-5 [T1 M3-MOTION] Use the Material 3 motion scheme, whose springs cover spatial and effects motion, instead of hand-tuned easing curves and durations.
- AND-6 [T1 AND-16-LARGE] Support predictive back. From target SDK 36 on Android 16, predictive back animations are on by default and `onBackPressed` is no longer called, so back handling uses the supported back APIs.
- AND-7 [T1 AND-ADAPTIVE-ICON] Ship the launcher icon as an adaptive icon with 108 by 108 dp layers. Keep the logo between 48 and 66 dp so no mask clips it, and add a monochrome layer for themed icons. From Android 16 QPR 2 the system themes icons that lack one.

## iOS

- IOS-1 [T1 HIG-COLOR] Use semantic system colours, or design-system colours that define light, dark and increased-contrast variants.
- IOS-2 [T1 HIG-MATERIALS] From iOS 26, standard bars and controls adopt Liquid Glass automatically. Do not use Liquid Glass in the content layer. Use standard materials for content backgrounds, and apply glass to custom controls sparingly.
- IOS-3 [T1 HIG-LAYOUT] Keep controls and readable text inside the safe area. Backgrounds may extend under the status bar, Dynamic Island and home indicator.
- IOS-4 [T1 HIG-HAPTICS] Use haptics sparingly and consistently, for discrete events such as a success, a warning or a toggle. Each haptic maps to one cause.
- IOS-5 [T1 HIG-APP-ICONS] Build the app icon at 1024 by 1024 px. Prefer layers in Icon Composer, which control how each part looks in every appearance, and accept a single flat image. Check the default, dark, clear and tinted appearances. Leave highlights, shadows, blurs and glows to the system, and include text only when it is essential to the brand.

## Web

- WEB-1 [T1 MDN-LANDMARKS, WCAG-1.3.1] Structure pages with landmark elements, such as `main`, `nav`, `header` and `footer`. Use `article` for self-contained content, which is not a landmark.
- WEB-2 [T1 WCAG-1.4.4, MDN-CLAMP] Fluid type uses `clamp()` with a `rem` minimum and a maximum at least twice the minimum, so browser zoom still reaches 200%.
- WEB-3 [T2 House] Define colour, radius, shadow and spacing tokens as CSS custom properties.
- WEB-4 [T2 House] Use container queries for component layout. Media queries still own page layout.
- WEB-5 [T1 MDN-APP-ICONS] Mark a manifest icon `maskable` only when its content sits inside the safe zone, a centred circle whose diameter is 80% of the icon's shorter side.
- WEB-6 [T2 EM-FAVICON, House] Ship a 32 px `favicon.ico`, an SVG icon that adapts to dark mode and a 180 px Apple touch icon. A site with a web app manifest adds 192 and 512 px icons and a 512 px maskable icon. Generate every size from one master SVG.

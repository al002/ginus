# Ginus desktop design system

Ginus is a desktop AI agent workspace. The interface puts task composition first, keeps session navigation close at hand and shows local-service and run states where they can be acted on.

## Visual direction

Cool greys provide a quiet work surface. Cobalt identifies the active agent mode, selected navigation, focus and the send action. The orbits mark the agent on a new session. A native system stack keeps the interface legible, local and multilingual.

## Tokens

The source of truth is `src/tokens.css`.

| Role | Light | Dark |
| --- | --- | --- |
| App background | `#f6f7fa` | `#0e121b` |
| Sidebar and input surface | `#f6f7fa` / `#fff` | `#0e121b` / `#171b24` |
| Primary text | `#161b26` | `#f2f5fb` |
| Cobalt action | `#1f2de6` | `#94b1ff` |
| Success, waiting, error | `#127554`, `#995609`, `#b43039` | `#67d6aa`, `#ffbb65`, `#ff9095` |

- **Typography** uses the OS UI stack and a monospace stack for code. Caption, UI, label, body, title and display sizes scale with the user's text-size preference.
- **Spacing** follows a 4px base, with named tokens for related controls, groups, sections and page gutters.
- **Shape** uses 5px utility, 8px control, 12px panel and 20px composer radii. Pill corners are reserved for task suggestions.
- **Surface** is conveyed through cool-grey fills, one-pixel borders and restrained shadows. There is no card gradient.
- **Motion** uses brief color and elevation feedback. The welcome mark enters once. Reduced-motion settings disable animations and transitions.
- **Layout** uses a flexible 224–264px navigation rail, a 736px conversation measure and a 784px settings/list measure. Below 768px the rail becomes a dismissible overlay.

## Components

Shared primitives live in `src/components/WorkspaceControls.tsx`, with form controls in `SettingsControls.tsx`, `FormControls.tsx` and `index.css`.

| Component | Variants and states |
| --- | --- |
| Navigation item | Default, hover, current page, keyboard focus, optional shortcut or count |
| Primary button | Cobalt fill, disabled, pressed, focus ring |
| Secondary button | Surface fill, border, disabled, pressed, focus ring |
| Icon button | Transparent default, hover, pressed, disabled, accessible name |
| Session composer | New task, follow-up, model selection, attachment, submitting, running, cancelling |
| Task suggestion | Four editable starting prompts, wraps at narrow widths |
| Status indicator | Connected, connecting/reconnecting, disconnected/configuration error |
| Empty state | Shared icon, heading and optional explanation |
| Preference control | Keyboard-operable language, theme and text-size segmented radios |
| Notice | Approval, interruption, service error or local preview status |

## Interaction and access

- `Ctrl/⌘ N` starts a session. `Ctrl/⌘ K` opens session search. `Ctrl/⌘ B` toggles navigation.
- Suggestions fill the composer and leave sending to the user.
- A connected, active run shows its phase. File-operation approval remains an explicit decision.
- Buttons and links use a 2px cobalt keyboard focus ring. Text fields show focus through their existing border or background, without an outer outline. Radio labels use an underline for keyboard focus.
- Light, dark and system themes, English and Simplified Chinese, reduced motion and three text sizes are supported.

## Product limitations reflected in the interface

Scheduled tasks remain local previews until the task API is connected. Run-now is disabled while it has no implementation. File attachments keep their names and sizes for the current interface and are not ingested by the runtime yet.

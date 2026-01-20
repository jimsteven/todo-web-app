# Task no Jutsu — Goal Hierarchy Design

## The Problem

Tasks feel like floating checkboxes. You want them connected to **purpose**:

```
🎯 Goals        "Become senior engineer" / "Ship product by Q2"
   └── 📁 Projects    "Auth system overhaul" / "Learn Rust"
          └── ☑️ Tasks       "Refactor login flow" / "Complete chapter 3"
```

## User Needs (from reflection)

| Need | Insight |
|------|---------|
| **Capture** | Tasks slip when not captured fast enough |
| **Morning clarity** | "Here's your day" not "here's your backlog" |
| **Auto-gathering** | Pull from Slack/email/calendar automatically |
| **Recurring tasks** | Stop re-adding the same weekly/daily items |
| **Guidance** | "What's next?" + "How am I doing?" |
| **Purpose** | Tasks should lead to bigger goals |

## Planned Features

1. **Daily Focus View** — Just today's 3-5 tasks
2. **Recurring Tasks** — Daily/weekly items that auto-regenerate
3. **Progress Pulse** — "You completed 4/6 tasks, moved 2 to tomorrow"
4. **Goal Hierarchy** — Goals → Projects → Tasks

---

## ✦ Chosen Design: Approach C + Scorecards + Today's Focus

See [mockup.html](./mockup.html) for the **interactive prototype**.

### Structure

```
┌─────────────────────────────────────────────────────────────────┐
│ GOALS SECTION                                                   │
├─────────────────────────────────────────────────────────────────┤
│ [+ Add a goal... (Enter)]                          [+ Goal btn] │
│                                                                 │
│ ▾ GOAL: Career Growth ████░░ 62% (3/5)       [+Proj] [+Task]    │
│   ☐ ● Review PRs weekly (goal-level task)                       │
│   ▾ PROJECT: Auth System (1/3)                        [+Task]   │
│       ☐ ● Refactor login flow                      [🎯 Focus]   │
│       ☐ ● Add OAuth2 support                                    │
│       ☑ ● Write auth documentation                              │
│   ▸ PROJECT: Learn Rust (0/1)                                   │
│                                                                 │
│ ▸ GOAL: Health & Fitness ███░░ 45%                              │
├─────────────────────────────────────────────────────────────────┤
│ 🎯 TODAY'S FOCUS (swimlane)                              [3]    │
│ ┌─ ☐ ● Refactor login flow                                      │
│ │     Career Growth / Auth System                               │
│ ├─ ☐ ● Review PRs weekly                                        │
│ │     Career Growth                                             │
│ └─ ☐ ● 30 min workout                                           │
│       Health & Fitness / Daily Habits                           │
├─────────────────────────────────────────────────────────────────┤
│ GOAL SCORECARDS                                                 │
│ ┌──────────────────┐ ┌──────────────────┐                       │
│ │ 🎯 Career Growth │ │ 🎯 Health        │                       │
│ │ ████████░░ 62%   │ │ █████░░░░░ 45%   │                       │
│ │ ↑ +8%            │ │ ↓ -2%            │                       │
│ │ Next: Refactor   │ │ Next: Workout    │                       │
│ └──────────────────┘ └──────────────────┘                       │
└─────────────────────────────────────────────────────────────────┘
```

### Key Behaviors

| Feature | Description |
|---------|-------------|
| **Quick add goal** | Input at top, similar to existing `todoInput`, Enter to submit |
| **Collapsible groups** | Goals and projects collapse/expand with ▾/▸ toggle |
| **Inline add buttons** | Each goal has `[+Proj]` `[+Task]`, each project has `[+Task]` |
| **Flexible hierarchy** | Goal → Task directly OR Goal → Project → Task |
| **Editable titles** | Click goal/project/task name to edit inline (contenteditable) |
| **Today's Focus** | Status on todos (`focusDate`), creates swimlane header |
| **Focus toggle** | Click 🎯 button on any task to add/remove from today's focus |
| **Goal scorecards** | Progress bars + momentum + next action at bottom |

---

## Data Model

### Goal

```javascript
{
  id: 'g_123',
  title: 'Career Growth',
  status: 'active',              // 'active' | 'paused' | 'archived'
  collapsed: false,              // UI state for expand/collapse
  order: 1,                      // Manual ordering
  createdAt: 1700000000000,
  updatedAt: 1700000000000,
}
```

### Project

```javascript
{
  id: 'p_456',
  goalId: 'g_123',               // Parent goal
  title: 'Auth System Overhaul',
  status: 'active',              // 'active' | 'paused' | 'done' | 'archived'
  collapsed: false,
  order: 1,
  createdAt: 1700000000000,
  updatedAt: 1700000000000,
}
```

### Task (extends existing todo)

```javascript
{
  id: 't_789',
  text: 'Refactor login flow',
  done: false,
  priority: 'high',              // 'high' | 'medium' | 'low'
  
  // Existing fields preserved...
  // quadrant, source, stale, timer, etc.
  
  // NEW: Hierarchy pointers
  goalId: 'g_123',               // Required for goal tree tasks (null for inbox)
  projectId: 'p_456',            // Optional (null = goal-level task)
  
  // NEW: Today's Focus
  focusDate: '2026-01-17',       // ISO date string, null if not focused
  focusRank: 1,                  // Ordering within Today's Focus
  
  createdAt: 1700000000000,
  updatedAt: 1700000000000,
  order: 1,
}
```

### Derived Helpers

```javascript
getProjectsByGoal(goalId)        // Projects under a goal
getTasksByGoal(goalId)           // Tasks with goalId but no projectId
getTasksByProject(projectId)     // Tasks under a project
getGoalProgress(goalId)          // % done based on all tasks
getProjectProgress(projectId)    // % done based on project tasks
getFocusedTasks()                // Tasks with focusDate === today
getGoalBreadcrumb(task)          // "Goal / Project" or "Goal"
```

---

## State Structure

```javascript
const state = {
  // Existing
  todos: [],
  
  // NEW
  goals: [],
  projects: [],
  
  // UI state
  ui: {
    editing: null,  // { type: 'goal'|'project'|'task', id }
  }
};
```

### Persistence

- Extend `save()` / `load()` to include `goals` and `projects`
- Migration: If `goals`/`projects` missing, default to `[]`
- Existing todos without `goalId` remain in inbox/unscoped

---

## CSS Classes

### Reuse existing
- `var(--surface)`, `var(--surface-alt)`, `var(--border)`, `var(--text-dim)`
- `.header-btn`, `.todo-ctrl` for buttons
- Existing typography (9-11px micro-UI)

### New classes

| Class | Purpose |
|-------|---------|
| `.goals-section` | Wrapper for entire Goals section |
| `.goals-quickadd` | Quick add input + button row |
| `.goal-group`, `.project-group` | Collapsible containers |
| `.group-header` | Header row with toggle, title, actions |
| `.group-body` | Collapsible content area |
| `.group-toggle` | Expand/collapse arrow |
| `.group-title` | Editable title (contenteditable) |
| `.group-actions` | Add buttons (show on hover) |
| `.task-item-row` | Task row within groups |
| `.task-focus-btn` | Toggle focus button |
| `.swimlane`, `.swimlane-header` | Today's Focus swimlane |
| `.scorecard` | Goal scorecard card |

---

## Event Handling

Use **event delegation** on `#goalsSection`:

### Click actions (data-action attribute)
- `toggle-goal` / `toggle-project` — Collapse/expand
- `toggle-done` — Mark task done/undone
- `toggle-focus` — Add/remove from Today's Focus
- `add-project` / `add-task-goal` / `add-task-project` — Add items
- `edit-title` — Start inline editing

### Keyboard
- `Enter` on editing title → Save
- `Escape` on editing title → Cancel
- `Enter` on quick add input → Add goal

---

## Implementation Order

1. **Data model** — Add `goals[]`, `projects[]` to state, extend todos with `goalId`, `projectId`, `focusDate`
2. **Goals tree render** — Collapsible groups with inline tasks
3. **Quick add** — Goal input at top
4. **Inline add buttons** — +Proj, +Task on hover
5. **Editable titles** — contenteditable with blur/enter/escape
6. **Today's Focus** — `focusDate` field + swimlane + toggle button
7. **Scorecards** — Progress bars with computed %
8. **Persistence** — Save/load goals and projects to localStorage

---

## Alternative Approaches (for reference)

See [mockup.html](./mockup.html) for visual mockups of all 8 approaches:

| # | Approach | Effort | Notes |
|---|----------|--------|-------|
| 1 | Sidebar Tree | M | Classic hierarchy, admin-heavy |
| 2 | Zoomable List | S | Scope bar + chips |
| 3 | Daily Focus + Scorecards | L | Original recommendation |
| A | Mini-Status Metadata | S-M | Popover on each task row |
| B | Top Strip Breadcrumbs | S | Scope chips in header |
| C | Collapsible Groups | M | **← Chosen base design** |
| D | Goal Lens Overlay | M | Temporary popover panel |
| E | Hover-Reveal Badge | S | Zero clutter, reveal on hover |

**Final choice:** Approach C (Collapsible Groups) + Approach 3 elements (Scorecards, Today's Focus swimlane)

---

## Next Steps

1. ✅ Review [mockup.html](./mockup.html) — interactive prototype
2. ✅ Finalize data model
3. ⬜ Implement in task-no-jutsu.html
4. ⬜ Add backend API for goals/projects
5. ⬜ Persistence to ~/.todos_data.json

# Refined PRD: Project Voice-Assist

## 1. Summary

Project Voice-Assist is a private-server Discord voice assistant that joins a user's voice channel, listens for a wake word, understands spoken requests, and responds through voice and optional text summaries.

The v1 product should focus on a reliable voice-first assistant experience for a personal/friend Discord server. It should not attempt full bot-to-bot orchestration in the first release. Core v1 capabilities are wake-word activation, spoken question answering, reminders/tasks, conversation memory, and clear listening-state feedback.

## 2. Product Goals

- Let users interact hands-free with a Discord assistant while already in a voice channel.
- Keep interactions concise and natural enough for live group conversation.
- Support useful personal-server workflows: answering questions, remembering context, setting reminders, and posting optional confirmations.
- Run primarily on the owner's personal PC using local models where practical.
- Treat the server as private/trusted, while still exposing clear listening indicators and memory controls.

## 3. Target Users

Primary audience:

- A private Discord server used by friends or a small personal group.

Primary use cases:

- Ask quick questions without leaving voice chat.
- Set reminders or lightweight tasks during conversation.
- Ask the assistant to remember useful context across sessions.
- Receive spoken answers, with optional text summaries for accessibility and later reference.

## 4. V1 Scope

Included in v1:

- Discord slash command to join the requester's current voice channel.
- Wake-word-gated voice interaction, using "Jarvis" as the default wake word.
- Voice activity detection and speech recognition.
- Natural-language intent routing for:
  - general Q&A
  - web/information lookup where available
  - reminders
  - task notes
  - memory recall and update
- Spoken responses in the voice channel.
- Optional text confirmations in a configured text channel.
- Conversation memory with rolling-window retention.
- Basic admin/user controls for memory and listening behavior.

Excluded from v1:

- Direct control of other Discord bots, including music bots like Euphony.
- Multi-server commercial deployment.
- Complex permissions, billing, dashboards, or public bot onboarding.
- Always-responding ambient conversation without a wake word.

## 5. Functional Requirements

### Voice Connection

- The bot must expose a `/join` command.
- When invoked, the bot joins the voice channel currently occupied by the requesting user.
- If the user is not in a voice channel, the bot returns a clear text response.
- The bot must expose a `/leave` command to disconnect from voice.
- The bot should automatically clean up voice resources after disconnecting.

### Activation & Listening

- The assistant remains passive until the wake word is detected.
- Default wake word: `Jarvis`.
- After wake-word detection, the bot captures the user's request, transcribes it, and routes it to the assistant pipeline.
- The bot must provide a clear listening signal, such as:
  - Discord status change
  - short audio cue
  - text indicator in the linked channel
- The bot should avoid responding to ordinary background conversation unless the wake word was detected.

### Speech & AI Stack

- v1 should assume local-first models for speech recognition, language understanding, and voice synthesis where practical.
- If local model performance is insufficient, the implementation may support provider adapters, but the PRD default is local models.
- The assistant should handle model failures gracefully with a short spoken/text fallback.

### Intent Handling

The assistant must classify requests into supported intents:

- `answer_question`: answer a general question or perform information retrieval.
- `set_reminder`: create a reminder for a user or group.
- `list_reminders`: list active reminders.
- `complete_task`: mark a task/reminder complete where applicable.
- `remember_fact`: store useful conversation memory.
- `recall_memory`: retrieve relevant stored context.
- `unknown`: ask a brief clarification or decline.

### Reminders & Tasks

- Users can create reminders using natural language.
- Reminders should support:
  - title/body
  - due time
  - creator
  - target user or group
  - source channel
  - completion state
- Reminder delivery may be text-first in v1, with optional spoken notification if the bot is connected to voice.
- The bot should confirm reminder creation.

### Conversation Memory

- The assistant may store useful conversation context and preferences.
- Retention policy: rolling window.
- The implementation should define a concrete window before build time, recommended default: last 30 days or latest N interactions, whichever is easier for the storage model.
- The bot must provide commands to:
  - view stored memory
  - delete memory for a user
  - disable memory for a user or server
- Raw audio should not be intentionally stored unless explicitly enabled for debugging.

### Text Output

- The bot may post concise text summaries for:
  - reminder confirmations
  - task updates
  - web answers
  - failures or clarifications
- Text output should be configurable per server/channel.
- Voice remains the primary interaction mode for v1.

### Bot-to-Bot Integration

- Bot-to-bot command orchestration is deferred from v1.
- The PRD should treat music-bot control and third-party bot triggering as future work.
- Future integration should prefer official APIs or supported Discord interactions over imitating user messages.

## 6. UX Requirements

- Responses should be brief by default, suitable for live conversation.
- The bot should not speak over users when avoidable.
- The bot should clearly indicate:
  - joined voice state
  - passive/listening state
  - processing state
  - error/failure state
- For ambiguous requests, the assistant should ask one short clarification.
- For failed requests, it should explain the failure briefly and offer the next valid action when obvious.

## 7. Non-Functional Requirements

### Privacy

- Intended deployment is a private, trusted Discord server.
- The bot must make listening behavior visible.
- Wake-word gating is required.
- Raw audio should not be stored by default.
- Conversation memory must use rolling retention and be user-deletable.
- Any future cloud provider mode must be explicitly configured and disclosed.

### Latency

Target conversational latency:

- Wake-word detection should feel near-immediate.
- After the user finishes speaking, the bot should begin responding quickly enough to avoid awkward silence.
- Target response start: under 3 seconds for simple local actions.
- Longer web or model operations should produce a brief "working on it" cue.

### Reliability

- The bot should recover gracefully from:
  - Discord voice disconnects
  - failed transcription
  - unsupported intent
  - unavailable local model
  - reminder scheduler failure
  - missing permissions
- Failures should not crash the bot process.

### Performance

- v1 is optimized for a personal PC, not large-scale hosting.
- The PRD should require clear minimum runtime expectations once model choices are finalized.
- The bot should avoid degrading Discord voice quality for other users.

## 8. Success Criteria

MVP is successful when:

- The bot can reliably join and leave a user's voice channel.
- The wake word activates the assistant without frequent false triggers in normal conversation.
- Users can ask spoken questions and receive spoken answers.
- Users can create and receive reminders.
- The assistant can remember and recall recent useful context within the rolling memory window.
- The bot provides visible or audible listening-state feedback.
- The bot remains stable during normal private-server use.

Suggested measurable targets:

- Wake-word false positives: low enough that users do not disable the bot during normal sessions.
- Simple command response start: under 3 seconds after speech ends.
- Reminder creation success: 95%+ for clear natural-language requests during testing.
- Voice session stability: no unexpected disconnects during a typical multi-hour server session.

## 9. Future Work

- Music bot or third-party bot integrations.
- Cloud deployment mode.
- More advanced permissions per role/channel.
- Configurable wake words.
- Multi-user speaker identification.
- Richer memory controls and summaries.
- Web dashboard for settings.
- Mobile-friendly admin controls.

## 10. Assumptions & Defaults

- V1 is for a private friend/personal Discord server.
- V1 runs from the owner's personal PC.
- V1 is voice-first, not text-first.
- Local models are the default AI stack.
- Wake-word activation remains required.
- Bot-to-bot orchestration is out of scope for v1.
- Conversation memory is included, using rolling-window retention.
- Raw audio is not intentionally stored by default.

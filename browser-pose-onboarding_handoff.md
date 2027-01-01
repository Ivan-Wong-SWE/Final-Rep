# Browser Pose and Height Onboarding Handoff

## Goal

Add initial height onboarding, cache the value locally and in Supabase user metadata, and provide browser live-camera and uploaded-video pose tracking with downloadable output and submission of height plus joint pixel paths to analysis.

## Current status

In progress. Height storage is implemented. The dashboard exposes live and upload modes and a download action, but the browser pose tracker is not implemented. The current output download contains an empty `reps` list and explicitly notes that pose capture and analysis submission are not connected. Do not treat this UI as a finished tracker.

## Files changed

- `my-app/package.json`, `my-app/package-lock.json`: added `@mediapipe/tasks-vision`.
- `my-app/src/workout_api.ts`: exported the Supabase client and added analysis request/pixel-path types and a request helper.
- `my-app/src/user_height.ts`: reads and writes height in Supabase user metadata and a persistent local storage cache. A profile metadata value refreshes the cache; a cached value is migrated to metadata when metadata is absent.
- `my-app/src/pages/dashboard.tsx`: added height onboarding UI and live/upload tracker controls with a placeholder JSON download.

## What failed

- No verification was run for these frontend changes.
- `npm install` completed, but npm reported 76 vulnerabilities in the dependency tree (10 low, 19 moderate, 42 high, 5 critical). No audit remediation was run.

## What comes next

1. Implement browser pose inference for webcam and uploaded video with MediaPipe Pose Landmarker.
2. Segment reps and extract the exercise-specific joint pixel path, body pixel height, duration, joint angles, and rule signals expected by `/workouts/{workout_id}/sets/{set_id}/analysis/evaluate`.
3. Connect measured reps to a workout set and call `evaluateSetAnalysis`; avoid manufacturing successful rule signals where the tracker cannot observe them.
4. Make the download action export actual captured/evaluated data, then remove the placeholder note.
5. Run the frontend TypeScript/build checks and relevant tests.

## Verification and manual checks

- `npm install @mediapipe/tasks-vision` — completed successfully; npm reported the audit counts above.
- No frontend build or tests were run.
- Manual check still needed: sign in, complete height onboarding, edit the Supabase profile height elsewhere and confirm cache refresh, then verify live camera, uploaded video, analysis submission, and downloaded data.

## Suggested commit message

`feat(frontend): add height onboarding and pose tracker entry points`

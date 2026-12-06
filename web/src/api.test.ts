// Compile-time contract; runtime regressions run via npm test (Node test runner).
import type { Session } from './api';
const valid: Session = { access_token: 'test-only', expires_at: 1, username: 'qa', is_admin: false };
// @ts-expect-error Admin permission must not accept a string from an unvalidated payload.
const invalid: Session = { ...valid, is_admin: 'true' };
void invalid;

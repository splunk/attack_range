import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";

import { initialize } from "@/api/client";
import { useAuth } from "@/auth/AuthContext";
import { Button } from "@/components/ui/Button";
import { Field, TextInput } from "@/components/ui/Field";
import { Modal } from "@/components/ui/Modal";
import { Notice } from "@/components/ui/Notice";
import { Page } from "@/components/ui/Page";
import { useToast } from "@/components/ui/Toaster";
import { PASSWORD_RULE, USER_NAME_RULE, passwordProblem, userNameProblem } from "@/lib/credentials";

export function SettingsPage() {
  const { user, logout, replaceSession } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const [userName, setUserName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [confirm, setConfirm] = useState(false);

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    const nameIssue = userNameProblem(userName);
    const passwordIssue = passwordProblem(password);
    if (nameIssue || passwordIssue) {
      setError(nameIssue || passwordIssue);
      return;
    }
    setError(null);
    setConfirm(true);
  }

  async function onConfirm() {
    setPending(true);
    setError(null);
    try {
      const result = await initialize(userName.trim().toLowerCase(), password);
      replaceSession(result.api_key, result.user_name);
      setPassword("");
      setUserName("");
      setConfirm(false);
      toast({
        title: "Credentials replaced",
        description: "This browser is using the new API key.",
      });
    } catch (err) {
      setConfirm(false);
      setError(err instanceof Error ? err.message : "Could not replace the credentials.");
    } finally {
      setPending(false);
    }
  }

  return (
    <Page title="Settings" description="This browser session and the credentials stored by the API.">
      <section className="rounded-lg border border-line bg-card p-5">
        <h2 className="text-sm font-medium">This browser</h2>
        <p className="mt-1 text-sm leading-6 text-muted">
          Signed in as <span className="text-ink">{user || "unknown"}</span>. The API key stays in this tab until you log out or close it.
        </p>
        <p className="mt-2 text-sm text-muted">
          Requests go to <span className="font-mono text-xs text-ink">{import.meta.env.VITE_API_BASE || "/api"}</span>.
          The dev server proxies that path to the Attack Range API.
        </p>
        <Button
          className="mt-4"
          variant="secondary"
          onClick={() => {
            logout();
            navigate("/login");
          }}
        >
          Log out
        </Button>
      </section>

      <section className="max-w-xl rounded-lg border border-line bg-card p-5">
        <h2 className="text-sm font-medium">Replace credentials</h2>
        <p className="mt-1 text-sm leading-6 text-muted">
          This replaces the user name, password, and API key on the API machine. Other clients need to sign in again. It is refused while any range is still built.
        </p>
        <form onSubmit={onSubmit} className="mt-4 flex flex-col gap-4">
          {error ? (
            <Notice title="Could not replace credentials" tone="error">
              {error}
            </Notice>
          ) : null}
          <Field label="User name" hint={USER_NAME_RULE}>
            <TextInput
              value={userName}
              onChange={(event) => setUserName(event.target.value)}
              autoComplete="username"
              autoCapitalize="off"
              spellCheck={false}
              required
            />
          </Field>
          <Field label="Password" hint={PASSWORD_RULE}>
            <TextInput
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete="new-password"
              required
            />
          </Field>
          <div>
            <Button type="submit" variant="danger">
              Replace credentials
            </Button>
          </div>
        </form>
      </section>

      <Modal
        open={confirm}
        onOpenChange={setConfirm}
        title="Replace the API key?"
        description="The current key stops working. This browser will keep the new key."
      >
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => setConfirm(false)}>
            Cancel
          </Button>
          <Button variant="danger" disabled={pending} onClick={() => void onConfirm()}>
            {pending ? "Replacing…" : "Replace credentials"}
          </Button>
        </div>
      </Modal>
    </Page>
  );
}

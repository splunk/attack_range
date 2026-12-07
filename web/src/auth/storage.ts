const KEY = "attack-range.api-key";
const USER = "attack-range.user";

export type Session = {
  apiKey: string;
  user: string;
};

export function readSession(): Session {
  return {
    apiKey: sessionStorage.getItem(KEY) ?? "",
    user: sessionStorage.getItem(USER) ?? "",
  };
}

export function writeSession(apiKey: string, user: string) {
  sessionStorage.setItem(KEY, apiKey);
  sessionStorage.setItem(USER, user);
}

export function clearSession() {
  sessionStorage.removeItem(KEY);
  sessionStorage.removeItem(USER);
}

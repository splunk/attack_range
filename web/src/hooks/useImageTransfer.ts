import { useCallback, useEffect, useRef, useState } from "react";

import {
  ApiError,
  discardStagedUpload,
  sendChunk,
  stagedUploadStatus,
  startStagedUpload,
  uploadImage,
} from "@/api/client";
import type { UploadAccepted, UploadBody } from "@/api/types";
import { fingerprint } from "@/lib/fingerprint";

const CHUNK_BYTES = 16 * 1024 * 1024;
const RETRIES = 3;

export type ImageSettings = Omit<UploadBody, "vhd">;

export type TransferState =
  | { phase: "idle" }
  | { phase: "reading"; file: File }
  | { phase: "sending"; file: File; received: number; rate: number | null; uploadId: string }
  | { phase: "paused"; file: File; received: number; uploadId: string }
  | { phase: "starting"; file: File; path: string }
  | { phase: "done"; file: File; path: string; accepted: UploadAccepted }
  | { phase: "error"; file: File | null; message: string; uploadId?: string; received?: number };

/**
 * Send a picked VHD to the API server in chunks, then start the image upload from the received copy.
 *
 * The file is always sent, also when browser and API run on one computer: the API usually runs in
 * a container that cannot see the browser's files. A paused or failed transfer resumes where it stopped.
 */
export function useImageTransfer(onStarted: (accepted: UploadAccepted) => void) {
  const [state, setState] = useState<TransferState>({ phase: "idle" });
  const abort = useRef<AbortController | null>(null);
  const job = useRef<{ file: File; settings: ImageSettings } | null>(null);
  const started = useRef(onStarted);
  started.current = onStarted;

  useEffect(() => () => abort.current?.abort(), []);

  const begin = useCallback(async (path: string) => {
    const current = job.current;
    if (!current) return;
    setState({ phase: "starting", file: current.file, path });
    try {
      const accepted = await uploadImage({ vhd: path, ...current.settings });
      setState({ phase: "done", file: current.file, path, accepted });
      started.current(accepted);
    } catch (err) {
      setState({ phase: "error", file: current.file, message: message(err, "Could not start the image upload.") });
    }
  }, []);

  const send = useCallback(
    async (uploadId: string, from: number) => {
      const current = job.current;
      if (!current) return;
      const { file } = current;
      const controller = new AbortController();
      abort.current = controller;
      let received = from;
      let rate: number | null = null;
      let failures = 0;
      setState({ phase: "sending", file, received, rate, uploadId });

      while (received < file.size) {
        const chunk = file.slice(received, Math.min(received + CHUNK_BYTES, file.size));
        const startedAt = performance.now();
        try {
          const status = await sendChunk(uploadId, received, chunk, controller.signal);
          const seconds = (performance.now() - startedAt) / 1000;
          const sample = seconds > 0 ? (status.received - received) / seconds : null;
          rate = sample === null ? rate : rate === null ? sample : rate * 0.7 + sample * 0.3;
          received = status.received;
          failures = 0;
          setState({ phase: "sending", file, received, rate, uploadId });
        } catch (err) {
          if (controller.signal.aborted) return;
          if (err instanceof ApiError && err.status === 409) {
            // The API has a different count, for example after a retried chunk. Continue from its count.
            received = (await stagedUploadStatus(uploadId)).received;
            continue;
          }
          failures += 1;
          if (failures > RETRIES || (err instanceof ApiError && err.status >= 400 && err.status < 500)) {
            setState({
              phase: "error",
              file,
              message: message(err, "The transfer stopped."),
              uploadId,
              received,
            });
            return;
          }
          await new Promise((resolve) => window.setTimeout(resolve, 1000 * 2 ** failures));
        }
      }
      const final = await stagedUploadStatus(uploadId);
      await begin(final.path);
    },
    [begin],
  );

  const start = useCallback(
    async (file: File, settings: ImageSettings) => {
      abort.current?.abort();
      job.current = { file, settings };
      try {
        setState({ phase: "reading", file });
        const print = await fingerprint(file);
        const staged = await startStagedUpload(print);
        if (staged.complete) {
          await begin(staged.path);
          return;
        }
        await send(staged.upload_id, staged.received);
      } catch (err) {
        setState({ phase: "error", file, message: message(err, "The upload could not start.") });
      }
    },
    [begin, send],
  );

  const pause = useCallback(() => {
    abort.current?.abort();
    setState((current) =>
      current.phase === "sending"
        ? { phase: "paused", file: current.file, received: current.received, uploadId: current.uploadId }
        : current,
    );
  }, []);

  const resume = useCallback(async () => {
    const current = state;
    if (current.phase !== "paused" && !(current.phase === "error" && current.uploadId)) return;
    const uploadId = current.uploadId as string;
    try {
      const status = await stagedUploadStatus(uploadId);
      if (status.complete) await begin(status.path);
      else await send(uploadId, status.received);
    } catch (err) {
      setState({ phase: "error", file: current.file, message: message(err, "Could not resume the transfer.") });
    }
  }, [state, begin, send]);

  const cancel = useCallback(async () => {
    abort.current?.abort();
    const current = state;
    const uploadId = "uploadId" in current ? current.uploadId : undefined;
    setState({ phase: "idle" });
    job.current = null;
    if (uploadId) {
      try {
        await discardStagedUpload(uploadId);
      } catch {
        // The partial file stays in ~/.attack_range/uploads; a later upload of the same file resumes it.
      }
    }
  }, [state]);

  const reset = useCallback(() => {
    abort.current?.abort();
    job.current = null;
    setState({ phase: "idle" });
  }, []);

  return { state, start, pause, resume, cancel, reset };
}

function message(err: unknown, fallback: string): string {
  return err instanceof Error && err.message ? err.message : fallback;
}

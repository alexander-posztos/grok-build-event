import { Icon } from "./icons";
import type { ScreenShareSurface } from "./livekitCall";

const SHARE_LABEL: Record<ScreenShareSurface, string> = {
  monitor: "Stop sharing screen",
  window: "Stop sharing window",
  browser: "Stop sharing tab",
  unknown: "Stop sharing",
};

// Icon-only toolbar buttons carry their name as tooltip and accessible label.
const tip = (label: string) => ({ title: label, "aria-label": label });

type Props = {
  callStatus: "idle" | "connecting" | "connected" | "error";
  micEnabled: boolean;
  paused: boolean;
  shareSurface: ScreenShareSurface | null;
  // Number of items not crossed out, shown in the items drawer button label.
  activeCount: number;
  // The sample board button only shows on an empty board.
  boardEmpty: boolean;
  itemsOpen: boolean;
  canExport: boolean;
  onStartCall: () => void;
  onToggleMic: () => void;
  onTogglePause: () => void;
  onToggleShare: () => void;
  onHangUp: () => void;
  onLoadSample: () => void;
  onToggleItems: () => void;
  onExport: () => void;
};

// The bottom toolbar: call controls while connected, the start call button otherwise, then
// the sample board, items drawer and export buttons.
export function ControlRail(props: Props) {
  const { callStatus, micEnabled, paused, shareSurface } = props;
  return (
    <div className="control-rail" role="toolbar" aria-label="Session controls">
      <span className={`status-dot ${callStatus}`} title={`Voice: ${callStatus}`} />
      {callStatus === "connected" ? (
        <>
          <button
            className={`btn btn-icon ${micEnabled ? "btn-active" : "btn-muted"}`}
            onClick={props.onToggleMic}
            disabled={paused}
            {...tip(micEnabled ? "Mute microphone" : "Unmute microphone")}
          >
            <Icon name={micEnabled ? "mic" : "micOff"} />
          </button>
          <button
            className={`btn btn-icon ${paused ? "btn-paused" : ""}`}
            onClick={props.onTogglePause}
            aria-pressed={paused}
            {...tip(paused ? "Resume" : "Mute all")}
          >
            <Icon name={paused ? "play" : "pause"} />
          </button>
          <button
            className={`btn btn-icon ${shareSurface ? "btn-active" : ""}`}
            onClick={props.onToggleShare}
            {...tip(shareSurface ? SHARE_LABEL[shareSurface] : "Share screen")}
          >
            <Icon name="screen" />
          </button>
          <button className="btn btn-icon btn-danger btn-hangup" onClick={props.onHangUp} {...tip("Hang up")}>
            <Icon name="phone" />
          </button>
        </>
      ) : (
        <button
          className="btn btn-icon btn-primary"
          onClick={props.onStartCall}
          disabled={callStatus === "connecting"}
          {...tip(callStatus === "connecting" ? "Connecting" : "Start call")}
        >
          <Icon name="phone" />
        </button>
      )}

      {props.boardEmpty && (
        <button className="btn btn-icon" onClick={props.onLoadSample} {...tip("Load sample board")}>
          <Icon name="sample" />
        </button>
      )}

      <button
        className={`btn btn-icon ${props.itemsOpen ? "btn-active" : ""}`}
        onClick={props.onToggleItems}
        aria-expanded={props.itemsOpen}
        {...tip(`Board items (${props.activeCount})`)}
      >
        <Icon name="list" />
      </button>

      <button className="btn btn-icon" onClick={props.onExport} disabled={!props.canExport} {...tip("Export Markdown")}>
        <Icon name="download" />
      </button>
    </div>
  );
}

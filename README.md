# CrowdShield

## Live CCTV Monitoring

Run one backend worker on the computer with the webcam or network access to
your cameras. From `backend`, with the project's Python environment active,
run `python -m uvicorn main:app --host 127.0.0.1 --port 8000 --workers 1`.
From `frontend`, run `npm run dev` and open [Live CCTV Monitoring](http://localhost:3000/live).

The live API accepts loopback connections from the local dashboard. If Next
uses another port, set `CROWDSHIELD_LIVE_ORIGIN` to its exact origin before
starting the backend. Keep the API on loopback. Do not proxy it to a public network.

1. Name the camera and choose a local webcam index (usually 0), a direct HTTP(S)
   camera stream such as MJPEG, or an RTSP stream. Use a stream address that
   the backend's OpenCV/FFmpeg build can decode.
2. Enter the actual capacity for the full view if known. Add the camera and
   select **Connect**. For polygons, choose **Edit camera** while online,
   use the snapshot to draw and save zones, then select **Apply changes**.
   Remove the full-view zone if it should not participate in scoring.
3. Check the count and alerts for each view separately. There is no combined
   count or cross-camera identity matching. Risk requires a configured zone,
   five seconds of continuous observations and enough tracked people
   (at least four speed samples for congestion). Missing inputs pause alerts.
4. Select **Disconnect** to release the camera. Closing the tab leaves monitoring
   running. A backend restart leaves cameras offline. Network addresses and
   credentials are held in process memory and must be entered again after restart.

Live mode runs standard YOLOv8n at 640 with a shared inference worker, targeting
at most four analyzed frames per second per camera. It skips queued frames under
load. Reconnection uses increasing delays of 1–30 seconds. Feed interruptions,
zone changes and long measurement gaps reset tracking and risk history.

SQLite stores camera settings, roughly one measurement per second per camera
and alert events in `live_cameras` and `live_samples`. Live images are not written
to disk. Samples have no automatic expiry. The dashboard shows the most recent
30 measurements and events per camera. To run the optional physical webcam test,
disconnect device 0 and run `python webcam_check.py` from `backend`. It uses a
temporary database and releases the camera on exit.

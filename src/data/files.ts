import pipelinePy from "../../pipeline.py?raw";
import mainPy from "../../main.py?raw";
import requirementsTxt from "../../requirements.txt?raw";
import dockerfileSrc from "../../Dockerfile?raw";

export interface DeployFile {
  name: string;
  lang: "python" | "bash";
  role: string;
  note: string;
  code: string;
}

export const DEPLOY_FILES: DeployFile[] = [
  {
    name: "pipeline.py",
    lang: "python",
    role: "ETL + scoring",
    note: "STAC search → dedupe to newest version → sign blob hrefs with an anonymous read-only SAS token (the data is free, but unsigned reads 409) → whole-tile ~50 m reads splatted into H×W class counts with np.searchsorted (zero rasterio window math, zero mosaic canvas) → hard habitat mask + degenerate-output guards → FMI weather (expanding bbox) → spatial scoring with a forest-edge bonus and hash jitter.",
    code: pipelinePy,
  },
  {
    name: "main.py",
    lang: "python",
    role: "FastAPI + folium",
    note: "Restart-loop proof: instant /health for Render probes, a startup daemon thread that rebuilds every 6 h (5-min retry on failure), and GET / serving the cache or a spinner page with a 5 s meta-refresh. CartoDB Positron, HeatMap (10/12/0.25), habitat overlay at 0.2 opacity, bottom-left legend.",
    code: mainPy,
  },
  {
    name: "requirements.txt",
    lang: "bash",
    role: "dependencies",
    note: "Eight pure-pip packages. rasterio's wheel bundles GDAL/PROJ internally — the only system add-on is libexpat1, installed in the Dockerfile.",
    code: requirementsTxt,
  },
  {
    name: "Dockerfile",
    lang: "bash",
    role: "image",
    note: "python:3.11-slim. One apt-get line installs libexpat1 + libgomp1 (~400 KB) — the two shared libs rasterio links against that slim omits. Boots uvicorn on 0.0.0.0:10000, Render's default port.",
    code: dockerfileSrc,
  },
];

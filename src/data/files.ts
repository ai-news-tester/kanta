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
    note: "STAC search → windowed rasterio reads → 25 m mosaic → 250 m fractions → hard habitat mask → FMI weather (expanding bbox) → deterministic scoring.",
    code: pipelinePy,
  },
  {
    name: "main.py",
    lang: "python",
    role: "FastAPI + folium",
    note: "6-hour in-memory cache, CartoDB Positron, HeatMap (green→yellow→orange→red), habitat GeoJson overlay at 0.2 opacity, bottom-left legend, red failure banner with zero heat points.",
    code: mainPy,
  },
  {
    name: "requirements.txt",
    lang: "bash",
    role: "dependencies",
    note: "Eight pure-pip packages. rasterio ships self-contained manylinux wheels — no system GIS libraries to install.",
    code: requirementsTxt,
  },
  {
    name: "Dockerfile",
    lang: "bash",
    role: "image",
    note: "python:3.11-slim, zero apt-get steps. Boots uvicorn on 0.0.0.0:10000 — Render's default port.",
    code: dockerfileSrc,
  },
];

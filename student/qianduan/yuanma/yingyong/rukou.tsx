import { QueryClientProvider } from "@tanstack/react-query";
import React from "react";
import ReactDOM from "react-dom/client";
import { RouterProvider } from "react-router-dom";

import { Boundary } from "./cuowu_bianjie";
import { queryClient } from "./huancun";
import { router } from "./luyou";
import "./yangshi.css";
import { initTheme } from "@/gongxiang/sheji/zhuti";
initTheme();
ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <Boundary>
      <QueryClientProvider client={queryClient}>
        <RouterProvider router={router} />
      </QueryClientProvider>
    </Boundary>
  </React.StrictMode>,
);

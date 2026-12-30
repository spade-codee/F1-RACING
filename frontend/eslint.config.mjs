import coreWebVitals from "eslint-config-next/core-web-vitals";

const config = [
  ...coreWebVitals,
  {
    rules: {
      // Pages reset their controls when the circuit changes. That costs one
      // extra render, so it is worth tidying up but not worth failing a build.
      "react-hooks/set-state-in-effect": "warn",
    },
  },
  { ignores: [".next/**", "next-env.d.ts"] },
];

export default config;

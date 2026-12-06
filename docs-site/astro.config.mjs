// @ts-check
import { defineConfig } from "astro/config";
import starlight from "@astrojs/starlight";

// https://astro.build/config
export default defineConfig({
  site: "https://protyposis.github.io",
  base: process.env.ASTRO_BASE ?? "/ha-adaptive-lighting-redux/",
  integrations: [
    starlight({
      title: "Adaptive Lighting Redux",
      description:
        "Home Assistant custom integration that adapts brightness and color temperature to the natural sun cycle.",
      logo: {
        light: "./src/assets/icon-light.png",
        dark: "./src/assets/icon-dark.png",
        replacesTitle: false,
      },
      social: [
        {
          icon: "github",
          label: "GitHub",
          href: "https://github.com/protyposis/ha-adaptive-lighting-redux",
        },
      ],
      editLink: {
        baseUrl:
          "https://github.com/protyposis/ha-adaptive-lighting-redux/edit/main/docs-site/",
      },
      sidebar: [
        {
          label: "Getting started",
          items: [
            { label: "Introduction", slug: "" },
            { label: "Installation", slug: "guides/installation" },
            { label: "First setup", slug: "guides/setup" },
          ],
        },
        {
          label: "Concepts",
          items: [
            { label: "Daily cycle", slug: "guides/daily-cycle" },
            { label: "Solar events", slug: "guides/solar-events" },
            { label: "Brightness curve", slug: "guides/visualizations" },
            { label: "Brightness adaptation", slug: "guides/brightness-adaptation" },
            { label: "Color adaptation", slug: "guides/color-adaptation" },
            { label: "Manual control", slug: "guides/manual-control" },
            { label: "Sleep mode", slug: "guides/sleep-mode" },
          ],
        },
        {
          label: "Configuration",
          items: [
            { label: "Controllers", slug: "guides/controllers" },
            { label: "Light customization", slug: "guides/light-customization" },
            { label: "Control modes", slug: "guides/light-control-mode" },
            { label: "Light groups", slug: "guides/light-groups" },
          ],
        },
        {
          label: "Reference",
          items: [
            { label: "Services", slug: "reference/services" },
            { label: "Sensors & switches", slug: "reference/sensors-switches" },
            { label: "Debugging", slug: "guides/debugging" },
            { label: "Comparison", slug: "guides/comparison" },
            { label: "Migration", slug: "guides/migration" },
            { label: "Removal", slug: "guides/removal" },
            { label: "Privacy", slug: "guides/privacy" },
          ],
        },
      ],
    }),
  ],
});

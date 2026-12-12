// A refused upload or a failed job. The sentence is the backend's own message (docs/api.md 2), shown as it came.
export default {
  props: {
    message: { type: String, required: true },
  },
  template: `
    <div class="error" role="alert">
      <p>{{ message }}</p>
      <slot />
    </div>
  `,
};

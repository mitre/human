<script setup>
import { inject, ref, onMounted, computed } from "vue";
import { storeToRefs } from "pinia";

const $api = inject("$api");

onMounted(async () => {});
</script>

<style scoped>
/* The words beside the boxes. Where there is no room for both, the boxes go below. */
.part {
  display: flex;
  flex-wrap: wrap;
  gap: 2rem;
  padding: 1.5rem 0;
}
.words {
  flex: 1 1 var(--size-field);
}
.words h1 {
  font-size: var(--size-letter-title);
}
.boxes {
  align-content: start;
  display: grid;
  flex: 3 1 var(--size-window-large);
  gap: 1.5rem;
}
.boxes.of-four {
  grid-template-columns: repeat(4, minmax(0, 1fr));
}
.boxes.of-two {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.human-box {
  background-color: black;
  border-radius: 25px;
  padding: 1.5rem;
}

/* The number of a step stands below its words */
.step {
  display: flex;
  flex-direction: column;
  gap: 1rem;
  justify-content: space-between;
}
.step .digit {
  font-size: var(--size-letter-title);
  line-height: 1;
  opacity: 30%;
}

.human-box h2 {
  font-size: 1.25rem;
  margin-bottom: 0.5rem;
}
.human-box hr {
  margin: 1.5rem 0;
}
/* A label and its field, or a label, a slider and its number. The label takes no more room than its words. */
.fields {
  align-items: center;
  display: grid;
  gap: 0.75rem 1rem;
  grid-template-columns: minmax(0, max-content) minmax(12em, 1fr);
}
.fields.with-number {
  grid-template-columns: minmax(0, max-content) minmax(6em, 1fr) var(--size-field-small);
}
.fields input[type="range"] {
  width: 100%;
}
.checkbox {
  align-items: baseline;
  display: flex;
  gap: 0.5rem;
  line-height: 1.5;
}

/* A name can be long, without a space */
.words h1,
code {
  overflow-wrap: anywhere;
}
code {
  display: block;
}
</style>

<script>
import { toast } from "bulma-toast";

export default {
  inject: ["$api"],
  data() {
    return {
      workflows: null,
      selectedWorkflows: [],
      commands: [],
      humans: [],
      selectedHuman: -1,
      humanName: "",
      selectedPlatform: "",
      serverIp: "",
      sleepInterval: 10,
      clusterSleepInterval: 500,
      tasksPerCluster: 5,
      commandBlock: "",
      isGenerating: false,
      isSecureContext: window.isSecureContext,
      isLeft: false,
    };
  },
  created() {
    this.initHuman();
  },
  beforeUnmount() {
    this.isLeft = true;
  },
  watch: {
    selectedHuman: "renderCommandBlock",
    serverIp: "renderCommandBlock",
  },
  methods: {
    initHuman() {
      this.serverIp = `${window.location.protocol}//${window.location.hostname}:${window.location.port}`;
      this.readLists();
    },
    // The server may only be starting: without an answer the page asks again every five seconds, and says so once
    readLists(isAgain = false) {
      if (this.isLeft) return;
      this.$api
        .get("/api/v2/plugins/human/workflows")
        .then((workflows) => {
          this.workflows = workflows.data;
          return this.$api.get("/api/v2/plugins/human/humans");
        })
        .then((humans) => {
          // Somebody can have built one while the answer was on its way: it stays, and it stays chosen
          const others = humans.data.filter(({ name }) => !this.humans.some((human) => human.name === name));
          this.humans = [...this.humans, ...others];
        })
        .catch((error) => {
          console.error(error);
          setTimeout(() => this.readLists(true), 5000);
          if (isAgain) return;
          toast({
            message: "Error loading workflows",
            position: "bottom-right",
            type: "is-warning",
            dismissible: true,
            pauseOnHover: true,
            duration: 2000,
          });
        });
    },
    generateHuman2() {
      if (this.isGenerating) return;
      if (!this.humanName) {
        toast({
          message: "Please enter a name for the human",
          position: "bottom-right",
          type: "is-warning",
          dismissible: true,
          pauseOnHover: true,
          duration: 2000,
        });
        return;
      }

      const validPlatforms = ["linux", "windows-psh", "darwin"];
      if (!validPlatforms.includes(this.selectedPlatform)) {
        toast({
          message: "Please select a valid platform",
          position: "bottom-right",
          type: "is-warning",
          dismissible: true,
          pauseOnHover: true,
          duration: 2000,
        });
        return;
      }

      if (this.selectedWorkflows.length === 0) {
        toast({
          message: "Please select at least one workflow",
          position: "bottom-right",
          type: "is-warning",
          dismissible: true,
          pauseOnHover: true,
          duration: 2000,
        });
        return;
      }

      const payload = {
        platform: this.selectedPlatform,
        name: this.humanName,
        task_cluster_interval: this.clusterSleepInterval,
        task_interval: this.sleepInterval,
        task_count: this.tasksPerCluster,
        tasks: this.selectedWorkflows,
        extra: this.commands.filter((command) => command.trim()),
      };

      this.isGenerating = true;
      this.$api
        .post("/api/v2/plugins/human/humans", payload)
        .then((response) => {
          // The server keeps one human of a name, so a new one takes the place of the old one
          const place = this.humans.findIndex((human) => human.name === response.data.name);
          const at = place < 0 ? this.humans.length : place;
          this.humans[at] = response.data;
          this.selectedHuman = at; // only now: the field cannot show an entry that is not in the list yet
          this.renderCommandBlock(); // the choice may be the same as before
          this.humanName = "";
          this.selectedPlatform = "";
          this.selectedWorkflows = [];
          this.commands = [];
          toast({
            message: "Human created",
            position: "bottom-right",
            type: "is-success",
            dismissible: true,
            pauseOnHover: true,
            duration: 2000,
          });
        })
        .catch((error) => {
          console.error(error);
          toast({
            message: "Error creating human",
            position: "bottom-right",
            type: "is-warning",
            dismissible: true,
            pauseOnHover: true,
            duration: 2000,
          });
        })
        .finally(() => {
          this.isGenerating = false;
        });
    },
    copyCommand() {
      if (!this.commandBlock) return;
      navigator.clipboard.writeText(this.commandBlock).then(() => {
        toast({
          message: "Copied to clipboard",
          position: "bottom-right",
          type: "is-success",
          dismissible: true,
          pauseOnHover: true,
          duration: 2000,
        });
      });
    },
    renderCommandBlock() {
      if (!this.humans[this.selectedHuman]) {
        this.commandBlock = ``;
        return;
      }
      const extra = this.formatExtra(
        this.humans[this.selectedHuman].extra,
        this.humans[this.selectedHuman].platform
      );
      switch (this.humans[this.selectedHuman].platform) {
        case "darwin":
        case "linux":
          this.commandBlock = `curl -sk -o '${
            this.humans[this.selectedHuman].name
          }.tar.gz' -X POST -H 'file:${
            this.humans[this.selectedHuman].name
          }.tar.gz' ${this.serverIp}/file/download 2>&1 && mkdir '${
            this.humans[this.selectedHuman].name
          }' && tar -C '${this.humans[this.selectedHuman].name}' -zxvf '${
            this.humans[this.selectedHuman].name
          }.tar.gz' && virtualenv -p python3 '${
            this.humans[this.selectedHuman].name
          }' && '${this.humans[this.selectedHuman].name}/bin/pip' install -r '${
            this.humans[this.selectedHuman].name
          }/requirements.txt' && '${
            this.humans[this.selectedHuman].name
          }/bin/python' '${
            this.humans[this.selectedHuman].name
          }/human.py' --clustersize ${
            this.humans[this.selectedHuman].tasks_per_cluster
          } --taskinterval ${
            this.humans[this.selectedHuman].task_interval
          } --taskgroupinterval ${
            this.humans[this.selectedHuman].task_cluster_interval
          } --extra ${extra}`;
          break;
        case "windows-psh":
          this.commandBlock = `$server='${
            this.serverIp
          }'; $url="$server/file/download"; $wc=New-Object System.Net.WebClient; $wc.Headers.add("file","${
            this.humans[this.selectedHuman].name
          }.zip"); $wc.DownloadFile($url, "$pwd\\${
            this.humans[this.selectedHuman].name
          }.zip"); Expand-Archive "${
            this.humans[this.selectedHuman].name
          }.zip" -DestinationPath "${
            this.humans[this.selectedHuman].name
          }" -Force; python.exe -m venv "${
            this.humans[this.selectedHuman].name
          }"; Start-Process -FilePath ".\\${
            this.humans[this.selectedHuman].name
          }\\Scripts\\pip.exe" -ArgumentList "install -r \`"${
            this.humans[this.selectedHuman].name
          }\`"\\requirements.txt" -Wait; Start-Process -FilePath ".\\\\${
            this.humans[this.selectedHuman].name
          }\\\\Scripts\\\\python.exe" -ArgumentList "\`"${
            this.humans[this.selectedHuman].name
          }\`"/human.py --clustersize ${
            this.humans[this.selectedHuman].tasks_per_cluster
          } --taskinterval ${
            this.humans[this.selectedHuman].task_interval
          } --taskgroupinterval ${
            this.humans[this.selectedHuman].task_cluster_interval
          } --extra ${extra}"`;
          break;
      }
    },
    // Each command as one word for human.py, just as it was written
    formatExtra(extra, platform) {
      const quote = platform === "windows-psh"
        // Inside the text for Start-Process: first as a Windows program reads quotes, then as PowerShell does, which also knows the curved ones
        ? (command) => `"${command.replace(/(\\*)"/g, '$1$1\\"').replace(/\\+$/, "$&$&")}"`.replace(/["\u201c-\u201e`$]/g, "`$&")
        : (command) => `'${command.replace(/'/g, "'\\''")}'`;
      return extra.map(quote).join(" ");
    },
  },
};
</script>

<template lang="pug">
div
  .part
    .words
      h1 Human
      p emulate human behavior
      p This plugin allows you to design a human that will emulate user behavior on an endpoint. Use the following instructions to build and deploy your own human.
    .boxes.of-four
      .human-box.step
        span Install Python3 on the target workstation
        .digit 1
      .human-box.step
        span Install Python3 Virtualenv on the target workstation
        .digit 2
      .human-box.step
        span Install Chrome on the target workstation
        .digit 3
      .human-box.step
        span Build a human below and run the download cradle on the target workstation
        .digit 4

  .part
    .words
      h1#human-name-header {{ humans[selectedHuman] ? humans[selectedHuman].name : 'Name...' }}
      p build your human
      p Design and generate your human here, or select a pre-existing human to deploy. Use the download command to install and start your human.
    .boxes.of-two
      #behavior-options.human-box
        .fields
          label(for="human-name") Name:
          input#human-name.input.is-small(v-model="humanName", type="text", placeholder="Enter human's name...")
          label(for="base-platform") Platform:
          .select.is-small.is-fullwidth
            select#base-platform(v-model="selectedPlatform")
              option(value="", disabled) Select target OS
              option(value="darwin") MacOS
              option(value="linux") Linux
              option(value="windows-psh") Windows (PowerShell)
        hr
        h2 Select your human's behaviors:
        ul#human-tasks
          li(v-for="workflow in workflows" :key="workflow.name")
            label.checkbox
              input(type="checkbox", :value="workflow.name", v-model="selectedWorkflows")
              span {{ workflow.description }}
        hr
        h2 Custom Commands:
        p.mb-3 They run only if you also select "Execute custom commands" above.
        .buttons
          button#append-command.button.is-small(type="button", @click="commands.push('')") Add Command
          button#clear-commands.button.is-small(type="button", :disabled="!commands.length", @click="commands = []") Clear Commands
        .field.has-addons(v-for="(command, place) in commands", :key="place")
          .control.is-expanded
            input.input.is-small(v-model="commands[place]", type="text", :aria-label="`Command ${place + 1}`", placeholder="Command")
          .control
            button.button.is-small(type="button", :aria-label="`Remove command ${place + 1}`", @click="commands.splice(place, 1)") Remove
        hr
        h2 Human behavior configuration:
        .fields.with-number
          label(for="human-task-interval") Task Sleep Interval
          input#human-task-interval(v-model="sleepInterval", type="range", min="5", max="50", name="human-task-interval")
          input#human-task-interval-text.input.is-small(v-model="sleepInterval", type="number", aria-label="Task Sleep Interval")
          label(for="human-cluster-interval") Task Cluster Sleep Interval
          input#human-cluster-interval(v-model="clusterSleepInterval", type="range", min="5", max="1000", name="human-cluster-interval")
          input#human-cluster-interval-text.input.is-small(v-model="clusterSleepInterval", type="number", aria-label="Task Cluster Sleep Interval")
          label(for="human-task-count") Tasks per Cluster
          input#human-task-count(v-model="tasksPerCluster", type="range", min="1", max="20", name="human-task-count")
          input#human-task-count-text.input.is-small(v-model="tasksPerCluster", type="number", aria-label="Tasks per Cluster")
        button#generateLayer.button.is-primary.is-small.is-fullwidth.mt-5(type="button", v-on:click="generateHuman2()", :disabled="isGenerating") Generate Human
      .human-box
        .fields
          label(for="server-ip") Caldera Server IP:
          input#server-ip.input.is-small(v-model="serverIp", type="text", placeholder="http://localhost:3000")
          label(for="existing-human") Select existing human:
          .select.is-small.is-fullwidth
            select#existing-human(v-model="selectedHuman")
              option(value=-1, disabled) Select existing human...
              option(v-for="(h, index) in humans", :key="h.name", :value="index") {{ h.name }}
        hr
        .box
          button.button.is-small.is-outlined.cmd-copy-button.mb-4(type="button", v-if="isSecureContext", v-on:click="copyCommand()", :disabled="!commandBlock")
            span.icon
              font-awesome-icon(icon="far fa-copy")
            span Copy
          code#delivery-commands(v-show="commandBlock") {{ commandBlock }}
</template>

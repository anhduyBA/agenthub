import hudson.model.Node
import hudson.plugins.git.BranchSpec
import hudson.plugins.git.GitSCM
import hudson.plugins.git.UserRemoteConfig
import hudson.security.FullControlOnceLoggedInAuthorizationStrategy
import hudson.security.HudsonPrivateSecurityRealm
import hudson.slaves.DumbSlave
import hudson.slaves.JNLPLauncher
import jenkins.model.Jenkins
import jenkins.model.JenkinsLocationConfiguration
import org.jenkinsci.plugins.workflow.cps.CpsScmFlowDefinition
import org.jenkinsci.plugins.workflow.job.WorkflowJob

def controller = Jenkins.get()
controller.numExecutors = 0
if (!controller.isUseSecurity()) {
    def access = new FullControlOnceLoggedInAuthorizationStrategy()
    access.allowAnonymousRead = false
    controller.authorizationStrategy = access
    def realm = new HudsonPrivateSecurityRealm(false)
    def password = UUID.randomUUID().toString()
    realm.createAccount('admin', password)
    controller.securityRealm = realm
    new File(controller.rootDir, 'secrets/agenthub-admin').text = password
    JenkinsLocationConfiguration.get().url = 'http://localhost:8080/'
}
controller.save()

def agentName = 'agenthub-python'
if (controller.getNode(agentName) == null) {
    def agent = new DumbSlave(agentName, '/home/jenkins/agent', new JNLPLauncher(true))
    agent.numExecutors = 1
    agent.mode = Node.Mode.EXCLUSIVE
    controller.addNode(agent)
}
new File('/run/agenthub/secret').text = controller.getComputer(agentName).jnlpMac

def jobName = 'AgentHub-CI'
def job = controller.getItem(jobName) ?: controller.createProject(WorkflowJob, jobName)
def remote = new UserRemoteConfig(System.getenv('AGENTHUB_REPOSITORY'), null, null, null)
def branch = new BranchSpec('*/' + System.getenv('AGENTHUB_BRANCH'))
def scm = new GitSCM([remote], [branch], null, null, [])
def pipeline = new CpsScmFlowDefinition(scm, 'Jenkinsfile')
pipeline.lightweight = true
job.definition = pipeline
job.save()
if (job.lastBuild == null && !job.inQueue) {
    job.scheduleBuild2(5)
}
